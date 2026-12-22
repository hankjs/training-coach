"""Inventory locally saved SFStats match metadata and reports. No game or network access."""

import argparse
import hashlib
import json
from pathlib import Path

if __package__:
    from .import_sfstats import MAX_BYTES, ImportFailure, dictionaries, html_values, import_bytes, loads
else:
    from import_sfstats import MAX_BYTES, ImportFailure, dictionaries, html_values, import_bytes, loads


MODE_NAMES = {1: 'Ranked', 3: 'Battle Hub', 4: 'Custom Room'}


def read_local(path):
    with path.open('rb') as stream:
        payload = stream.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ImportFailure('Local input exceeds the 32 MiB limit.')
    return payload


def source_id(payload):
    return hashlib.sha256(payload).hexdigest()


def page_values(payload):
    text = payload.decode('utf-8-sig')
    if text.lstrip().startswith(('{', '[')):
        return [loads(text)]
    return html_values(text)


def integer(value, minimum=0):
    if isinstance(value, int) and not isinstance(value, bool) and value >= minimum:
        return value


def identity(value):
    if isinstance(value, str) and value and len(value) <= 64 and value.isascii() and value.isalnum():
        return value


def match_metadata(payload):
    """Read set-level display MR and per-match metadata without assuming MR time."""
    sha = source_id(payload)
    for item in dictionaries(page_values(payload)):
        a, b = item.get('a'), item.get('b')
        games = item.get('games')
        if isinstance(a, dict) and isinstance(b, dict) and isinstance(games, list):
            for game in games:
                if not isinstance(game, dict):
                    continue
                replay = identity(game.get('replayId'))
                if replay:
                    characters = [integer(game.get('aCharacterId'), 1), integer(game.get('bCharacterId'), 1)]
                    # The MR is associated with the listed character in the set,
                    # so a switch or unknown character makes that side's MR unknown.
                    mr = [integer(player.get('mr')) if character is not None
                          and character == integer(player.get('characterId'), 1) else None
                          for player, character in zip((a, b), characters)]
                    yield replay, {
                        'source_sha256': sha, 'metadata_type': 'set', 'order': 'set_a_b',
                        'battle_type_id': integer(item.get('battleTypeId')),
                        'played_at': game.get('playedAt'),
                        'character_ids': characters,
                        'display_mr': mr,
                        'historical_mr_verified': False,
                        'site_availability': (game.get('availability')
                                              if game.get('availability') in ('available', 'requestable') else None)
                    }
        home, away = item.get('home'), item.get('away')
        replay = identity(item.get('replayId'))
        home_side = integer(item.get('homeSide'), 1)
        if replay and isinstance(home, dict) and isinstance(away, dict) and home_side in (1, 2):
            players = (home, away) if home_side == 1 else (away, home)
            capture = item.get('replayCapture')
            ready = isinstance(capture, dict) and capture.get('status') == 'ready'
            yield replay, {
                'source_sha256': sha, 'metadata_type': 'match', 'order': 'player_1_2',
                'battle_type_id': integer(item.get('battleTypeId')),
                'played_at': item.get('playedAt'),
                'character_ids': [integer(player.get('characterId'), 1) for player in players],
                'display_mr': [integer(player.get('mr')) for player in players],
                'historical_mr_verified': False,
                'site_availability': 'available' if ready else None
            }


def observed_track(track, width):
    """Count structurally readable source-frame tuples; their semantics remain unknown."""
    if not isinstance(track, list):
        return 0
    return sum(isinstance(row, list) and len(row) >= width
               and integer(row[0]) is not None
               and integer(row[1]) is not None
               and (width == 2 or integer(row[2], 1) is not None)
               for row in track)


def report_metadata(payload):
    """Use the existing importer to validate saved raw report/HTML/job inputs."""
    doc = import_bytes(payload)
    report = doc['source']
    observations = doc['observations']
    timeline = observations['timeline']['source'] or {}
    players = timeline.get('players', [])
    # Timeline entries are source-clock samples/segments. Presence is an
    # inventory fact, independent of continuity and native alignment.
    track_counts = []
    for player in sorted(players, key=lambda p: p['player']):
        track_counts.append({
            'side': player['player'],
            **{name: observed_track(player.get(name), 3 if name == 'actions' else 2)
               for name in ('actions', 'inputs')},
            **{name: len(player[name]) if isinstance(player.get(name), list) else 0
               for name in ('hp', 'drive', 'super', 'x')}
        })
    frame_tracks = len(track_counts) == 2 and all(
        player['actions'] and player['inputs'] for player in track_counts
    )
    obs_counts = {}
    for name, key in [('actions', 'events'), ('input_transitions', 'events'), ('scenarios', 'records')]:
        section = observations[name]['source'] or {}
        obs_counts[name] = len(section.get(key, []))
    replay = identity(doc['identity']['replay_id'])
    if replay is None:
        raise ImportFailure('Invalid replay ID.')
    return replay, {
        'source_sha256': source_id(payload),
        'character_ids': [integer(player['source_character_id'], 1) for player in doc['identity']['players']],
        'source_timing': report['timing'],
        'source_sample_count': report['sample_count'],
        'report_truncated': report['truncated'],
        'timeline_truncated': timeline.get('truncated'),
        'source_sim_frames_declared': (timeline.get('available') or {}).get('simFrames') if isinstance(timeline.get('available'), dict) else None,
        'round_count_in_timeline': len(timeline['rounds']) if isinstance(timeline.get('rounds'), list) else None,
        'frame_level_tracks_present': frame_tracks,
        'native_frame_alignment_verified': False,
        'track_counts': track_counts,
        'observation_counts': obs_counts
    }


def consensus(values):
    known = {value for value in values if value is not None}
    return next(iter(known)) if len(known) == 1 else None


def inventory(page_payloads, report_payloads):
    matches = {}
    for payload in page_payloads:
        for replay, row in match_metadata(payload):
            rows = matches.setdefault(replay, {'metadata': [], 'reports': []})['metadata']
            if row not in rows:
                rows.append(row)
    for payload in report_payloads:
        replay, row = report_metadata(payload)
        rows = matches.setdefault(replay, {'metadata': [], 'reports': []})['reports']
        if row not in rows:
            rows.append(row)

    result = []
    for replay, entry in sorted(matches.items()):
        metadata, reports = entry['metadata'], entry['reports']
        mode = consensus(row['battle_type_id'] for row in metadata)
        # A/B ordering in set cards is independent of player slots. Preserve
        # source order and reconcile a reversed pair only when identities agree.
        ordered = reports + [r for r in metadata if r['order'] == 'player_1_2']
        # A partial slot source never establishes which player the set called A.
        # Never fill missing slots from a set, even when one side looks plausible.
        characters = [consensus(row['character_ids'][side] for row in (ordered or metadata))
                      for side in (0, 1)]
        if ordered and None not in characters:
            for row in metadata:
                ids = row['character_ids']
                if row['order']=='set_a_b' and None not in ids and sorted(ids)!=sorted(characters):
                    characters = [value if characters.count(value)<=ids.count(value) else None for value in characters]
        availability = {row['site_availability'] for row in metadata} - {None}
        result.append({
            'replay_id': replay,
            'battle_type_id': mode,
            'battle_type': MODE_NAMES.get(mode),
            'ranked': mode == 1 if mode is not None and mode in MODE_NAMES else None,
            'character_ids': characters,
            'character_order': 'player_1_2' if ordered else 'set_a_b',
            'historical_mr_status': 'unverified' if metadata else 'missing',
            'character_rank_evidence': [None, None],
            'character_rank_status': 'missing',
            'site_available': 'available' in availability if availability else None,
            'local_report_present': bool(reports),
            'frame_level_tracks_present': any(row['frame_level_tracks_present'] for row in reports),
            **entry
        })
    return {'scope': 'Local source inventory; MR timestamps and native frame alignment are unverified.',
            'matches': result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--page', action='append', type=Path, default=[],
                        help='Locally saved match list SSR HTML or JSON')
    parser.add_argument('--report', action='append', type=Path, default=[],
                        help='Locally saved raw SFStats report/HTML/job JSON')
    args = parser.parse_args()
    if not args.page and not args.report:
        parser.error('Specify at least one --page or --report.')
    try:
        result = inventory(map(read_local, args.page), map(read_local, args.report))
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (ImportFailure, OSError, UnicodeError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
