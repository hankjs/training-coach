"""Local index for ranked replay research. Raw sources stay at their original paths.

The source-clock sample quota is separate from native frame verification. Rank
snapshots establish cohort membership at the snapshot date, never historical MR.
"""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

if __package__:
    from .import_sfstats import ImportFailure, dictionaries, import_bytes
    from .ranked_inventory import consensus, identity, integer, page_values, read_local, source_id
    from .ranked_quota import MAX_MATCHES_PER_PLAYER, MAX_PLAYERS_PER_CHARACTER, select_quota
else:
    from import_sfstats import ImportFailure, dictionaries, import_bytes
    from ranked_inventory import consensus, identity, integer, page_values, read_local, source_id
    from ranked_quota import MAX_MATCHES_PER_PLAYER, MAX_PLAYERS_PER_CHARACTER, select_quota


# Explicit source ID -> normalized name from the locally inspected SFStats
# character catalog (chunk 1653-bed40ef253a1055e.js, SHA-256
# 998d81fbfe93605428b15ad605dd7f9fe3aed5a534c98d9608e294c939a9c35c).
# Do not interpret these integers as IDs in the native game build.
SFSTATS_CHARACTERS = dict(enumerate((
    'ryu', 'luke', 'kimberly', 'chunli', 'manon', 'zangief', 'jp', 'dhalsim',
    'cammy', 'ken', 'deejay', 'lily', 'aki', 'rashid', 'blanka', 'juri',
    'marisa', 'guile', 'ed', 'ehonda', 'jamie', 'akuma'), 1))
SFSTATS_CHARACTERS.update(dict(enumerate((
    'sagat', 'mbison', 'terry', 'mai', 'elena', 'cviper', 'alex', 'ingrid',
    'yasmine', 'arjun'), 25)))

TARGET_PLAYERS = MAX_PLAYERS_PER_CHARACTER
TARGET_MATCHES = TARGET_PLAYERS * MAX_MATCHES_PER_PLAYER
MAX_PLAYER_SHARE = .10


def normalized_name(value):
    name = re.sub(r'[^a-z0-9]', '', value.lower()) if isinstance(value, str) else ''
    return 'lily' if name == 'lilly' else name


def selected_character(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    return SFSTATS_CHARACTERS.get(value, normalized_name(value))


def player_id(value):
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if isinstance(value, str) and re.fullmatch(r'\d{1,20}', value):
        return value
    return None


def packed(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def public_url(value, providers):
    if not value:
        return None
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or parsed.netloc not in providers or parsed.fragment
            or not parsed.path.startswith('/')):
        raise ImportFailure('Expected an HTTPS public source URL for this provider.')
    return value


class SourceHTML(HTMLParser):
    """Extract canonical location and explicit ROBKOF world character table rows."""

    def __init__(self, payload):
        super().__init__(convert_charrefs=True)
        self.canonical = None
        self.heading = ''
        self.in_heading = False
        self.rows = []
        self.row = None
        self.cell = None
        self.outdated = False
        self.in_alert = False
        self.alert = ''
        self.feed(payload.decode('utf-8-sig'))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get('class', '').split()
        if tag == 'link' and attrs.get('rel') == 'canonical':
            self.canonical = attrs.get('href')
        elif tag == 'h1' and 'sf6-title' in classes:
            self.in_heading = True
        elif tag == 'p' and 'sf6-alert' in classes:
            self.in_alert = True
        elif tag == 'tr':
            self.row = {}
        elif tag == 'td' and self.row is not None:
            self.cell = next((name for name in ('sf6-rank', 'sf6-player', 'sf6-fighter')
                              if name in classes), None)
            if self.cell:
                self.row[self.cell] = ''
        elif tag == 'a' and self.cell == 'sf6-player' and self.row is not None:
            href = attrs.get('href', '')
            if urlsplit(href).netloc in ('', 'robkof.com', 'www.robkof.com'):
                match = re.search(r'/player/conta-(\d+)/?$', urlsplit(href).path)
                if match:
                    self.row['fighter_id'] = player_id(match[1])

    def handle_endtag(self, tag):
        if tag == 'tr':
            if self.row and 'sf6-rank' in self.row:
                self.rows.append(self.row)
            self.row = None
            self.cell = None
        elif tag == 'td':
            self.cell = None
        elif tag == 'h1':
            self.in_heading = False
        elif tag == 'p':
            if self.in_alert:
                self.outdated = 'outdated' in self.alert.lower()
            self.in_alert = False

    def handle_data(self, data):
        if self.in_heading:
            self.heading += data
        if self.in_alert:
            self.alert += data
        if self.cell and self.row is not None:
            self.row[self.cell] += data


def source_location(payload, supplied, providers):
    if supplied:
        return public_url(supplied, providers)
    if payload.lstrip().startswith(b'<'):
        return public_url(SourceHTML(payload).canonical, providers)
    return None


def list_rows(value):
    return value if isinstance(value, list) else []


def character_rank(player, character_id):
    """Extract explicitly ranked character accolades, independently of MR."""
    for accolade in list_rows(player.get('accolades')):
        if (isinstance(accolade, dict) and accolade.get('kind') == 'ladder-character'
                and integer(accolade.get('characterId'), 1) == character_id
                and character_id in SFSTATS_CHARACTERS):
            rank = integer(accolade.get('rank'), 1)
            if rank:
                observed = accolade.get('observedAt')
                yield rank, observed if isinstance(observed, str) else None, 'sfstats-character-accolade'


def page_rows(payload):
    """Keep unordered set participant pairs and ordered match participant pairs.

    A set can swap P1/P2. Replay identity deduplication compares participant pairs
    independently of position. Explicit per-match homeSide remains available.
    """
    rank_rows = []
    match_rows = []
    candidates = set()

    def collect_player(player):
        if not isinstance(player, dict):
            return None
        uid = player_id(player.get('fighterId'))
        if uid:
            for accolade in list_rows(player.get('accolades')):
                if not isinstance(accolade, dict):
                    continue
                char = integer(accolade.get('characterId'), 1)
                for rank, observed_at, basis in character_rank({'accolades': [accolade]}, char):
                    rank_rows.append((uid, SFSTATS_CHARACTERS[char], rank, observed_at, basis))
            ladder = player.get('ladderPositions') or {}
            if isinstance(ladder, dict):
                for row in list_rows(ladder.get('characters')):
                    if not isinstance(row, dict):
                        continue
                    char = integer(row.get('characterId'), 1)
                    rank = integer(row.get('rank'), 1)
                    if char in SFSTATS_CHARACTERS and rank:
                        rank_rows.append((uid, SFSTATS_CHARACTERS[char], rank, None,
                                          'sfstats-player-character-ladder'))
        return uid

    def record(replay, item, game, players, characters, ordered):
        matches = [(collect_player(p), integer(c, 1)) for p, c in zip(players, characters)]
        capture = game.get('replayCapture')
        match_rows.append((replay, {
            'battle_type_id': integer(item.get('battleTypeId')),
            'played_at': game.get('playedAt'),
            'players': matches,
            'side_order_verified': ordered,
            'round_count': integer(game.get('rounds'), 1),
            'site_available': (game.get('availability') == 'available' or
                               (isinstance(capture, dict) and capture.get('status') == 'ready'))
        }))

    for item in dictionaries(page_values(payload)):
        a, b, games = item.get('a'), item.get('b'), item.get('games')
        if isinstance(a, dict) and isinstance(b, dict) and isinstance(games, list):
            for game in games:
                if not isinstance(game, dict):
                    continue
                replay = identity(game.get('replayId'))
                if replay:
                    record(replay, item, game, (a, b),
                           (game.get('aCharacterId'), game.get('bCharacterId')), False)
        replay = identity(item.get('replayId'))
        if replay:
            candidates.add(replay)
            battle = item.get('battle')
            if (isinstance(battle, dict) and battle.get('replayId', replay) == replay
                    and item.get('set') is None):
                participants = list_rows(battle.get('players'))
                if len(participants) == 2 and all(isinstance(p, dict) for p in participants):
                    identified = []
                    for p in participants:
                        link = p.get('href')
                        account = re.fullmatch(r'/players/[^/?#]+-([0-9]{10})', link) if isinstance(link, str) else None
                        if not account or p.get('fighterId') is not None and player_id(p['fighterId']) != account[1]:
                            break
                        identified.append(dict(p, fighterId=account[1]))
                    if len(identified) == 2:
                        record(replay, battle, battle, identified,
                               [p.get('characterId') for p in identified], False)
            home, away = item.get('home'), item.get('away')
            side = integer(item.get('homeSide'), 1)
            if isinstance(home, dict) and isinstance(away, dict) and side in (1, 2):
                players = (home, away) if side == 1 else (away, home)
                record(replay, item, item, players, [p.get('characterId') for p in players], True)
            else:
                slots = list_rows(item.get('players'))
                if len(slots) == 2 and all(isinstance(p, dict) for p in slots):
                    sides = {integer(p.get('side'), 1): p for p in slots}
                    if set(sides) == {1, 2}:
                        players = (sides[1], sides[2])
                        details = item
                        scores = [list_rows(p.get('rounds')) for p in players]
                        if (isinstance(item.get('capture'), dict) and item['capture'].get('status') == 'ready'
                                and item['capture'].get('replayId', replay) == replay
                                and item.get('rounds') is None and len(scores[0]) in (2,3)
                                and len(scores[0]) == len(scores[1])
                                and all(integer(x) is not None for score in scores for x in score)):
                            details = dict(item, rounds=len(scores[0]))
                        record(replay, item, details, players, [p.get('characterId') for p in players], True)
        collect_player(item)
    return candidates, match_rows, rank_rows


def robkof_rows(payload):
    html = SourceHTML(payload)
    prefix = 'SF6 World Ranking · '
    if not html.heading.strip().startswith(prefix):
        raise ImportFailure('ROBKOF source must be a world ranking for an explicit character.')
    character = normalized_name(html.heading.strip()[len(prefix):])
    if character not in SFSTATS_CHARACTERS.values():
        raise ImportFailure('Unknown character name in ranking heading.')
    rows = []
    for row in html.rows:
        rank_text = row['sf6-rank'].strip()
        uid = row.get('fighter_id')
        rank = int(rank_text) if rank_text.isascii() and rank_text.isdecimal() else None
        if (rank and uid and normalized_name(row.get('sf6-fighter')) == character):
            basis = 'robkof-world-character-table'
            if html.outdated:
                basis += '-marked-outdated'
            # The change column's reference date is not the current rank date.
            rows.append((uid, character, rank, None, basis))
    if not rows:
        raise ImportFailure('No explicit character rank and CFN ID pairs found.')
    if len({r[0] for r in rows}) != len(rows):
        raise ImportFailure('Conflicting or duplicate rows in character ranking.')
    return rows


def participant_orders(rows):
    """Resolve identity pairs using all known fields, including partial slots."""
    pairs = {tuple(sorted(tuple(p) for p in row['players'])) for row in rows
             if all(p[0] is not None and p[1] is not None for p in row['players'])}
    if len(pairs) != 1:
        return []
    pair = next(iter(pairs))
    if pair[0][0] == pair[1][0]:
        return []

    def agrees(observed, ordered):
        return all((uid is None or uid == known_uid) and (char is None or char == known_char)
                   for (uid, char), (known_uid, known_char) in zip(observed, ordered))

    return [order for order in (pair, pair[::-1]) if all(
        agrees(row['players'], order) or (not row['side_order_verified']
                                         and agrees(row['players'], order[::-1]))
        for row in rows)]


def report_info(payload):
    doc = import_bytes(payload)
    source = doc['source']
    timeline = doc['observations']['timeline']['source'] or {}
    action_section = doc['observations']['actions']['source'] or {}
    input_section = doc['observations']['input_transitions']['source'] or {}
    problems = []
    if integer(source['sample_count'], 1) is None:
        problems.append('missing_or_invalid_sample_count')
    rounds = timeline.get('rounds')
    ranges = []
    if isinstance(rounds, list):
        for index, row in enumerate(rounds):
            if (not isinstance(row, dict) or row.get('round') != index
                    or integer(row.get('startFrame')) is None or integer(row.get('endFrame')) is None
                    or row['startFrame'] >= row['endFrame']
                    or (ranges and row['startFrame'] <= ranges[-1][1])):
                break
            ranges.append((row['startFrame'], row['endFrame']))
    if not isinstance(rounds, list) or len(ranges) != len(rounds) or len(ranges) < 2:
        problems.append('missing_or_invalid_round_ranges')
    if source['truncated'] is not False or timeline.get('truncated') is not False:
        problems.append('missing_or_true_truncation_flag')
    if any(value not in (None, 0) for value in source['omitted_events'].values()):
        problems.append('omitted_source_events')
    if not action_section or not input_section:
        problems.append('missing_action_or_input_section')
    available = timeline.get('available') or {}
    if not isinstance(available, dict) or available.get('simFrames') is not True or available.get('inputs') is not True:
        problems.append('missing_source_frame_or_input_availability')
    players = timeline.get('players') or []
    if len(players) != 2:
        problems.append('missing_player_tracks')
    frame_counts = {}
    discontinuities = []
    for player in players:
        actions = player.get('actions')
        inputs = player.get('inputs')
        action_end = None
        if not isinstance(actions, list) or not actions or not all(
                isinstance(row, list) and len(row) == 3 and integer(row[0]) is not None
                and integer(row[1]) is not None and integer(row[2], 1) is not None for row in actions):
            problems.append(f'player_{player["player"]}_invalid_action_track')
        elif (any(a[0] + a[2] != b[0] for a, b in zip(actions, actions[1:]))
              or (ranges and (actions[0][0] > ranges[0][0]
                              or actions[-1][0] + actions[-1][2] <= ranges[-1][1]))):
            problems.append(f'player_{player["player"]}_action_track_gap')
            # Preserve inclusive source indices. Never fill gaps or infer the action.
            changes = Counter()
            for first, _, length in actions:
                changes[first] += 1
                changes[first + length] -= 1
            if ranges:
                changes[ranges[0][0]] += 0
                changes[ranges[-1][1] + 1] += 0
            if any(a[0] > b[0] for a, b in zip(actions, actions[1:])):
                problems.append(f'player_{player["player"]}_action_track_out_of_order')
            active = 0
            points = sorted(changes)
            for start, stop in zip(points, points[1:]):
                active += changes[start]
                if active == 1:
                    continue
                discontinuities.append({
                    'side': player['player'], 'kind': 'gap' if active == 0 else 'overlap',
                    'first': start, 'last': stop - 1,
                    'round_indices': [i for i, (lo, hi) in enumerate(ranges) if lo < stop and hi >= start]})
        else:
            action_end = actions[-1][0] + actions[-1][2] - 1
            frame_counts[str(player['player'])] = sum(row[2] for row in actions)
        if not isinstance(inputs, list) or not inputs or not all(
                isinstance(row, list) and len(row) == 2 and integer(row[0]) is not None
                and integer(row[1]) is not None for row in inputs):
            problems.append(f'player_{player["player"]}_invalid_input_track')
        elif (any(a[0] >= b[0] for a, b in zip(inputs, inputs[1:]))
              or (ranges and inputs[0][0] > ranges[0][0])
              or (action_end is not None and inputs[-1][0] > action_end)):
            problems.append(f'player_{player["player"]}_input_track_gap')
    replay = identity(doc['identity']['replay_id'])
    if not replay:
        raise ImportFailure('Invalid replay ID.')
    characters = [integer(p['source_character_id'], 1) for p in doc['identity']['players']]
    if any(c is None for c in characters):
        problems.append('missing_report_character_id')
    return replay, {
        'character_ids': characters, 'source_timing': source['timing'],
        'source_sample_count': source['sample_count'], 'source_round_count': len(ranges),
        'action_discontinuities': discontinuities,
        'source_action_frame_counts': frame_counts,
        'source_track_sha256': source_id(packed({
            'characters': characters, 'rounds': ranges,
            'tracks': sorted(players, key=lambda player: player['player']),
            'source_timing': source['timing']}).encode()),
        'source_complete': not problems, 'missing': problems,
        'unreliable_chord_players': input_section.get('unreliableChordPlayers') or [],
        'native_frame_alignment_verified': False,
        'game_build_verified': False,
    }


SCHEMA = '''
CREATE TABLE IF NOT EXISTS sources (
    sha256 TEXT PRIMARY KEY, path TEXT NOT NULL, url TEXT, received_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS replays (replay_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS candidates (
    replay_id TEXT NOT NULL REFERENCES replays(replay_id),
    source_sha256 TEXT NOT NULL REFERENCES sources(sha256),
    PRIMARY KEY(replay_id, source_sha256)
);
CREATE TABLE IF NOT EXISTS metadata (
    replay_id TEXT NOT NULL REFERENCES replays(replay_id),
    source_sha256 TEXT NOT NULL REFERENCES sources(sha256), row_json TEXT NOT NULL,
    PRIMARY KEY(replay_id, source_sha256, row_json)
);
CREATE TABLE IF NOT EXISTS reports (
    replay_id TEXT PRIMARY KEY REFERENCES replays(replay_id),
    source_sha256 TEXT NOT NULL REFERENCES sources(sha256), row_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rankings (
    source_sha256 TEXT NOT NULL REFERENCES sources(sha256),
    fighter_id TEXT NOT NULL, character TEXT NOT NULL, rank INTEGER NOT NULL,
    observed_at TEXT NOT NULL, basis TEXT NOT NULL,
    PRIMARY KEY(source_sha256, fighter_id, character, rank, observed_at, basis)
);
CREATE INDEX IF NOT EXISTS rank_by_player ON rankings(fighter_id, character, rank);
'''


class RankedStore:
    """Offline durable deduplication index. Writes are transactional and idempotent."""

    def __init__(self, db_path):
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript(SCHEMA)
        self._refresh_report_metadata()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.db.close()

    def _refresh_report_metadata(self):
        """Revalidate previously indexed development reports from the same source."""
        rows = self.db.execute('''SELECT reports.*, sources.path FROM reports
            JOIN sources ON sources.sha256=reports.source_sha256
            WHERE instr(reports.row_json, '"action_discontinuities"')=0
               OR instr(reports.row_json, '"source_track_sha256"')=0''').fetchall()
        with self.db:
            for row in rows:
                old = json.loads(row['row_json'])
                if 'action_discontinuities' in old and 'source_track_sha256' in old:
                    continue
                try:
                    payload = read_local(Path(row['path']))
                    if source_id(payload) != row['source_sha256']:
                        raise ImportFailure('Report source hash changed.')
                    replay, info = report_info(payload)
                    if replay != row['replay_id']:
                        raise ImportFailure('Report replay ID changed.')
                    if old.get('conflicting_source_hashes'):
                        info['conflicting_source_hashes'] = old['conflicting_source_hashes']
                except (OSError, ValueError):
                    info = {**old, 'source_complete': False,
                            'missing': ['source_needs_reinspection']}
                self.db.execute('''UPDATE reports SET row_json=? WHERE replay_id=?
                    AND source_sha256=? AND row_json=?''',
                    (packed(info), row['replay_id'], row['source_sha256'], row['row_json']))

    def _source(self, path, payload, url):
        sha = source_id(payload)
        self.db.execute('''INSERT INTO sources VALUES (?, ?, ?, ?)
            ON CONFLICT(sha256) DO UPDATE SET path=excluded.path,
                url=COALESCE(sources.url, excluded.url)''',
            (sha, str(Path(path).resolve()), url, datetime.now(timezone.utc).isoformat()))
        return sha

    def _candidate(self, replay, sha):
        self.db.execute('INSERT OR IGNORE INTO replays VALUES (?)', (replay,))
        self.db.execute('INSERT OR IGNORE INTO candidates VALUES (?, ?)', (replay, sha))

    def _ranks(self, sha, rows):
        self.db.executemany('INSERT OR IGNORE INTO rankings VALUES (?, ?, ?, ?, ?, ?)',
                            ((sha, uid, char, rank, date or '', basis)
                             for uid, char, rank, date, basis in rows))

    def ingest_page(self, path, source_url=None):
        """Import raw candidate IDs, match identities, and explicit rank evidence."""
        payload = read_local(Path(path))
        url = source_location(payload, source_url, ('sfstats.app',))
        candidates, matches, ranks = page_rows(payload)
        with self.db:
            sha = self._source(path, payload, url)
            for replay in candidates:
                self._candidate(replay, sha)
            for replay, row in matches:
                self._candidate(replay, sha)
                self.db.execute('INSERT OR IGNORE INTO metadata VALUES (?, ?, ?)',
                                (replay, sha, packed(row)))
            self._ranks(sha, ranks)
        return {'source_sha256': sha, 'replay_ids': sorted(candidates | {r for r, _ in matches}),
                'rank_evidence_rows': len(set(ranks))}

    def ingest_ranking(self, path, source_url=None):
        """Ingest a saved ROBKOF world character table or explicit SFStats ranks."""
        payload = read_local(Path(path))
        url = source_location(payload, source_url, ('sfstats.app', 'robkof.com', 'www.robkof.com'))
        if url and urlsplit(url).netloc in ('robkof.com', 'www.robkof.com'):
            ranks = robkof_rows(payload)
        else:
            _, _, ranks = page_rows(payload)
            if not ranks:
                raise ImportFailure('No explicit player-linked character rankings found.')
        with self.db:
            sha = self._source(path, payload, url)
            self._ranks(sha, ranks)
        return {'source_sha256': sha, 'rank_evidence_rows': len(set(ranks))}

    def ingest_report(self, path, source_url=None):
        """Reference an existing local raw report. Complete, valid reports win over partials."""
        payload = read_local(Path(path))
        replay, row = report_info(payload)
        url = source_location(payload, source_url, ('sfstats.app',))
        with self.db:
            # A write lock serializes checks and the canonical report selection.
            self.db.execute('INSERT OR IGNORE INTO replays VALUES (?)', (replay,))
            old = self._report(replay)
            old_valid = bool(old and self._source_valid(old['source_sha256']))
            keep_old = bool(old_valid and (old['source_complete'] or not row['source_complete']))
            if keep_old and old['source_complete'] and row['source_complete']:
                old_track = old.get('source_track_sha256')
                if old_track is None:
                    # DBs created by an earlier development revision can recover
                    # the canonical fingerprint from the already validated file.
                    _, old_info = report_info(read_local(Path(old['local_path'])))
                    old_track = old_info['source_track_sha256']
                if old_track != row['source_track_sha256']:
                    sha = self._source(path, payload, url)
                    canonical = self.db.execute('SELECT row_json FROM reports WHERE replay_id=?',
                                                (replay,)).fetchone()
                    canonical_row = json.loads(canonical['row_json'])
                    conflicts = set(canonical_row.get('conflicting_source_hashes', []))
                    conflicts.add(sha)
                    canonical_row['conflicting_source_hashes'] = sorted(conflicts)
                    self.db.execute('UPDATE reports SET row_json=? WHERE replay_id=?',
                                    (packed(canonical_row), replay))
            elif not keep_old:
                sha = self._source(path, payload, url)
                self.db.execute('''INSERT INTO reports VALUES (?, ?, ?) ON CONFLICT(replay_id)
                    DO UPDATE SET source_sha256=excluded.source_sha256, row_json=excluded.row_json''',
                    (replay, sha, packed(row)))
        return self.reuse(replay)

    def _source_valid(self, sha):
        row = self.db.execute('SELECT path FROM sources WHERE sha256=?', (sha,)).fetchone()
        try:
            return bool(row and source_id(read_local(Path(row['path']))) == sha)
        except (OSError, ValueError):
            return False

    def _report(self, replay):
        row = self.db.execute('''SELECT reports.*, sources.path, sources.url FROM reports
            JOIN sources ON sources.sha256=reports.source_sha256 WHERE replay_id=?''',
            (replay,)).fetchone()
        if row:
            return {**json.loads(row['row_json']), 'source_sha256': row['source_sha256'],
                    'local_path': row['path'], 'source_url': row['url']}
        return None

    def reuse(self, replay_id):
        """Check the exact replay and original file SHA before a download."""
        if not identity(replay_id):
            raise ImportFailure('Invalid replay ID.')
        report = self._report(replay_id)
        indexed = self.db.execute('SELECT 1 FROM replays WHERE replay_id=?', (replay_id,)).fetchone()
        valid = bool(report and self._source_valid(report['source_sha256']))
        if valid:
            status = ('conflicting_reports' if report.get('conflicting_source_hashes') else
                      'complete_source' if report['source_complete'] else 'partial_source')
        elif report:
            status = 'missing_or_changed_source'
        else:
            status = 'candidate_only' if indexed else 'unknown_replay'
        return {'replay_id': replay_id, 'can_reuse': valid, 'status': status,
                'needs_review': bool(report and report.get('conflicting_source_hashes')),
                'needs_complete_report': not (valid and report['source_complete']),
                **(report or {'local_path': None})}

    def progress(self, character_ids=None, *, verify=True):
        """Count distinct ranked games with verified source and cohort membership.

        character_ids refer to SFStats source IDs, or normalized character names.
        Progress is by name; callers can map to their own game roster explicitly.
        """
        selected = ({selected_character(c) for c in character_ids}
                    if character_ids is not None else set(SFSTATS_CHARACTERS.values()))
        selected.discard('')
        validity = {}

        def valid(sha):
            if sha not in validity:
                validity[sha] = self._source_valid(sha) if verify else True
            return validity[sha]

        rank_index = defaultdict(list)
        stale_rank_index = defaultdict(set)
        for row in self.db.execute('''SELECT rankings.*, sources.url FROM rankings
            JOIN sources ON sources.sha256=rankings.source_sha256 WHERE rank<=50'''):
            if row['url'] and valid(row['source_sha256']):
                if row['basis'].endswith('-marked-outdated'):
                    stale_rank_index[row['character']].add(row['fighter_id'])
                else:
                    rank_index[(row['fighter_id'], row['character'])].append(dict(row))
        metadata = defaultdict(list)
        for row in self.db.execute('SELECT * FROM metadata'):
            if valid(row['source_sha256']):
                metadata[row['replay_id']].append(json.loads(row['row_json']))
        reports = {row['replay_id']: (row['source_sha256'], json.loads(row['row_json']))
                   for row in self.db.execute('SELECT * FROM reports')}
        groups = {char: defaultdict(list) for char in selected}
        pending = {char: Counter() for char in selected}
        totals = Counter()
        verified_references = []
        for (replay,) in self.db.execute('SELECT replay_id FROM replays ORDER BY replay_id'):
            rows = metadata[replay]
            mode = consensus(row['battle_type_id'] for row in rows)
            report_entry = reports.get(replay)
            report = report_entry[1] if report_entry and valid(report_entry[0]) else None
            orders = participant_orders(rows)
            players = orders[0] if orders else ()
            chars = {SFSTATS_CHARACTERS[c] for row in rows for _, c in row['players'] if c in SFSTATS_CHARACTERS}
            if report:
                chars.update(SFSTATS_CHARACTERS[c] for c in report['character_ids'] if c in SFSTATS_CHARACTERS)
            rounds = consensus(row['round_count'] for row in rows)
            matching_orders = [order for order in orders if report and
                               [p[1] for p in order] == report['character_ids']]
            character_match = bool(matching_orders)
            full = bool(report and report['source_complete'] and character_match and rounds
                        and rounds == report['source_round_count']
                        and not report.get('conflicting_source_hashes'))
            eligible = defaultdict(set)
            for uid, c in players:
                char = SFSTATS_CHARACTERS.get(c)
                if rank_index.get((uid, char)):
                    eligible[char].add(uid)
            if mode is None:
                status = 'missing_or_conflicting_mode'
            elif mode != 1:
                status = 'non_ranked'
            elif not players:
                status = 'missing_or_conflicting_player_identity'
            elif not report:
                status = 'missing_or_changed_report'
            elif report.get('conflicting_source_hashes'):
                status = 'conflicting_reports'
            elif not character_match:
                status = 'report_character_conflict'
            elif not full:
                status = 'incomplete_report_or_round_count'
            elif not eligible:
                status = 'missing_top50_rank'
            elif not selected.intersection(eligible):
                status = 'only_unselected_character_qualified'
            else:
                status = 'qualified_source'
            totals[status] += 1
            for char in sorted(chars & selected):
                char_status = status
                if mode == 1 and players and not eligible.get(char):
                    char_status = 'missing_top50_rank' if full else status
                elif status == 'qualified_source' and not eligible.get(char):
                    char_status = 'missing_top50_rank'
                refs = sorted(eligible.get(char, ()))
                groups[char][char_status].append((replay, refs))
                if mode == 1:
                    if not refs:
                        pending[char]['rank_evidence'] += 1
                    if not players:
                        pending[char]['player_identity'] += 1
                    if not report:
                        pending[char]['report'] += 1
                    elif not full:
                        pending[char]['report_completeness_or_match_metadata'] += 1
                elif mode is None:
                    pending[char]['ranked_mode'] += 1
                if char_status == 'qualified_source':
                    verified_references.append({'replay_id': replay, 'character': char,
                                                'eligible_fighter_ids': refs,
                                                'participant_source_sides': {
                                                    uid: (next(i for i, p in enumerate(matching_orders[0], 1) if p[0] == uid)
                                                          if len(matching_orders) == 1 else None)
                                                    for uid in refs},
                                                'report_source_sha256': report_entry[0]})
        rank_by_character = defaultdict(dict)
        for (uid, char), accounts in rank_index.items():
            rank_by_character[char][uid] = min(row['rank'] for row in accounts)
        result = {}
        assignments = {}
        for char, group in sorted(groups.items()):
            qualified = group['qualified_source']
            ranks = rank_by_character[char]
            cohort, assignment = select_quota(qualified, ranks)
            assignments[char] = assignment
            assigned = Counter(assignment.values())
            verified_players = Counter(uid for _, players in qualified for uid in players)
            count = len(assignment)
            share = max(assigned.values(), default=0) / count if count else 0.0
            result[char] = {
                'qualified_source_matches': count, 'native_verified_matches': 0,
                'verified_source_matches': len(qualified), 'over_quota_source_matches': len(qualified) - count,
                'verified_player_matches': dict(sorted(verified_players.items())),
                'quota_fighter_ids': cohort,
                'distinct_sampled_players': len(assigned), 'assigned_player_matches': dict(assigned),
                'max_player_share': share, 'balanced': bool(count and share <= MAX_PLAYER_SHARE),
                'matches_remaining': max(0, TARGET_MATCHES - count),
                'players_remaining': max(0, TARGET_PLAYERS - len(assigned)),
                'quota_met': count == TARGET_MATCHES and len(assigned) == TARGET_PLAYERS,
                'pending_by_reason': {status: len(rows) for status, rows in group.items()
                                      if status != 'qualified_source'},
                'requirements_pending': dict(pending[char]),
                'top50_source_players': len(ranks),
                'outdated_top50_source_players': len(stale_rank_index[char]),
            }
        references = [{**ref, 'assigned_fighter_id': assignments[ref['character']][ref['replay_id']]}
                      for ref in verified_references if ref['replay_id'] in assignments[ref['character']]]
        verified_replays = {ref['replay_id'] for ref in verified_references}
        selected_replays = {ref['replay_id'] for ref in references}
        return {'source_hashes_checked': verify, 'target_matches_per_character': TARGET_MATCHES,
                'minimum_players_per_character': TARGET_PLAYERS, 'preferred_max_player_share': MAX_PLAYER_SHARE,
                'quota_player_limit': TARGET_PLAYERS, 'quota_matches_per_player': MAX_MATCHES_PER_PLAYER,
                'quota_scope': 'up to 50 distinct verified top-50 source accounts per character, at most 10 matches each; '
                               'historical account selection prioritizes distinct assignable games; mirror games count once per character',
                'rank_scope': 'explicit snapshot membership; rank at match time unverified',
                'unique_replays_by_status': dict(totals), 'characters': result,
                'unique_verified_source_replays': len(verified_replays),
                'unique_quota_selected_replays': len(selected_replays),
                'unique_verified_replays_excluded_by_quota': len(verified_replays - selected_replays),
                'qualified_character_references': references}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True)
    sub = parser.add_subparsers(dest='operation', required=True)
    for cmd in ('page', 'ranking', 'report'):
        operation = sub.add_parser(cmd)
        operation.add_argument('path', type=Path)
        operation.add_argument('--source-url')
    verify = sub.add_parser('reuse')
    verify.add_argument('replay_id')
    stats = sub.add_parser('progress')
    stats.add_argument('--character', action='append')
    stats.add_argument('--indexed-only', action='store_true')
    args = parser.parse_args()
    try:
        with RankedStore(args.db) as store:
            if args.operation == 'reuse':
                result = store.reuse(args.replay_id)
            elif args.operation == 'progress':
                result = store.progress(args.character, verify=not args.indexed_only)
            else:
                result = getattr(store, 'ingest_' + args.operation)(args.path, args.source_url)
    except (ImportFailure, OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
