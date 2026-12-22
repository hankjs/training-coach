"""Audit selected ranked trajectories and publish source-clock research clips.

Clips preserve observed states, source labels and outcomes with replay/track
provenance. Source capture frames, estimated video seconds and native game
frames are separate. No native distance, timing or alternative is certified.
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import closing
import gzip
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from urllib.parse import urlsplit
import zlib

from .archive_io import digest, encode, save
from . import import_sfstats
from .ranked_inventory import integer, read_local
from .ranked_store import SFSTATS_CHARACTERS


SCHEMA = 'footwork-coach.ranked-decisions.v1'
ACTION_CHOICES = {'normal', 'special', 'super', 'throw', 'throw_tech', 'drive_rush',
                  'drive_impact', 'drive_reversal', 'drive_parry', 'jump', 'dash', 'backdash'}
CHANGE_FIELDS = ('actions', 'inputs', 'hp', 'drive', 'super', 'x')
SPAN_FIELDS = ('airborne', 'burnout', 'cornered', 'stun')


def require(condition, message):
    if not condition:
        raise ValueError(message)


class SideTrack:
    def __init__(self, rows, first, last):
        self.rows = rows
        self.frames = {}
        for field in CHANGE_FIELDS:
            values = rows[field]
            require(bool(values) and all(integer(row[0]) is not None for row in values),
                    f'invalid {field} rows')
            # Some source action intervals repeat an ID but still represent
            # separate segments. Frame continuity is verified independently.
            self.frames[field] = [row[0] for row in values]
            require(all(a < b for a, b in zip(self.frames[field], self.frames[field][1:])),
                    f'non-increasing {field} changes')
        actions = rows['actions']
        require(all(len(a) == 3 and integer(a[1]) is not None and integer(a[2], 1) is not None
                    for a in actions), 'invalid action intervals')
        require(all(a[0] + a[2] == b[0] for a, b in zip(actions, actions[1:]))
                and actions[0][0] <= first and actions[-1][0] + actions[-1][2] > last,
                'gap or overlap in source action coverage')
        require(rows['inputs'][0][0] <= first and rows['inputs'][-1][0] < actions[-1][0] + actions[-1][2],
                'invalid input coverage')

    def latest(self, field, frame):
        index = bisect_right(self.frames[field], frame) - 1
        return self.rows[field][index] if index >= 0 else None

    def state(self, frame):
        state = {field: self.latest(field, frame) for field in CHANGE_FIELDS}
        for field in SPAN_FIELDS:
            state[field] = [row for row in self.rows.get(field, []) if row[0] <= frame <= row[1]]
        return state


def round_for(rounds, frame):
    return next((r for r in rounds if r['startFrame'] <= frame <= r['endFrame']), None)


def clips(document, assignments):
    """Return one replay's audit and clips. All frame intervals are source capture indices."""
    identity = document['identity']
    observations = document['observations']
    timeline = observations['timeline']['source']
    rounds = timeline['rounds']
    require(len(rounds) >= 2 and all(r['round'] == i and integer(r['startFrame']) is not None
            and integer(r['endFrame']) is not None and r['startFrame'] < r['endFrame']
            for i, r in enumerate(rounds)) and all(a['endFrame'] < b['startFrame'] for a, b in zip(rounds, rounds[1:])),
            'invalid replay round ranges')
    require(document['source']['truncated'] is False and timeline['truncated'] is False
            and timeline['available']['simFrames'] is True and timeline['available']['inputs'] is True,
            'incomplete source tracks')
    require(set(p['player'] for p in timeline['players']) == {1, 2}, 'missing source side')
    base, last = rounds[0]['startFrame'], rounds[-1]['endFrame']
    sides = {p['player']: SideTrack(p, base, last) for p in timeline['players']}
    fps = timeline['fps']
    report_offset = document['clocks']['report_events']['video_offset_seconds_raw']
    timeline_offset = timeline['frameOffsetSeconds']
    require(fps == 60 and abs(base / fps + timeline_offset - report_offset) <= .001,
            'unverified source report/capture clock relation')
    # The first-round offset joins report events for all rounds. Round starts
    # after round zero are never added again.
    assigned_sides = {ref['side'] for ref in assignments if ref['side'] in sides}
    stats = Counter()
    discrepancies = []
    result = []
    scenarios = observations['scenarios']['source'] or {}

    def record(kind, index, source, frame, end, round_row, actor=None, contact=None):
        contact = frame if contact is None else contact
        require(round_row['startFrame'] <= contact <= frame <= end <= round_row['endFrame'], 'clip outside round')
        first = max(round_row['startFrame'], contact - 30)
        finish = min(round_row['endFrame'], end + 30)
        states = {str(side): {str(tick): track.state(tick) for tick in sorted({first, contact, frame, end, finish})}
                  for side, track in sides.items()}
        result.append({'kind': kind, 'source_index': index, 'source': source,
                       'round': round_row['round'], 'anchor_capture_frame': frame,
                       'source_capture_interval': [first, finish],
                       'estimated_video_seconds': [round(t / fps + timeline_offset, 3) for t in (first, finish)],
                       'states_at_capture_frames': states, 'actor_side': actor})
        stats['clips_' + kind] += 1

    for name, events in (
            ('action', observations['actions']['source']['events']),
            ('health', observations['health_events']['source']),
            ('input', observations['input_transitions']['source']['events'])):
        for index, event in enumerate(events):
            frame = base + event['frame']
            round_row = round_for(rounds, frame)
            if (round_row is None or event['round'] != round_row['round']
                    or abs(event['seconds'] - (event['frame'] / fps + report_offset)) > .001):
                stats[name + '_clock_conflict'] += 1
                discrepancies.append({'kind': name, 'index': index, 'reason': 'clock_or_round_conflict',
                                      'source': event})
                continue
            stats[name + '_clock_match'] += 1
            if name == 'input':
                # Input event clock can be checked without decoding opaque masks.
                continue
            track = sides[event['player']]
            current = track.latest('actions' if name == 'action' else 'hp', frame)
            exact = (current is not None and (current[1] == event['actionId'] if name == 'action'
                     else current == [frame, event['healthAfter']]))
            if not exact:
                stats[name + '_content_conflict'] += 1
                discrepancies.append({'kind': name, 'index': index, 'reason': 'timeline_value_conflict',
                                      'source': event, 'capture_frame': frame, 'timeline_row': current})
                continue
            stats[name + '_content_match'] += 1
            if name == 'action' and event['mechanic'] in ACTION_CHOICES and event['player'] in assigned_sides:
                end = min(base + event['endFrame'], round_row['endFrame'])
                if end >= frame:
                    record('action_' + event['mechanic'], index, event, frame, end, round_row, event['player'])
            elif name == 'health':
                record('health_change', index, event, frame, frame, round_row)

    for index, scenario in enumerate(scenarios.get('records', [])):
        frame = scenario['frame']
        end = scenario['outcome']['frame']
        contact = scenario['contactFrame']
        round_row = round_for(rounds, frame)
        if (round_row is None or round_row['round'] != scenario['round']
                or not round_row['startFrame'] <= contact <= frame <= end <= round_row['endFrame']):
            stats['scenario_clock_conflict'] += 1
            discrepancies.append({'kind': 'scenario', 'index': index, 'reason': 'clock_or_round_conflict',
                                  'source': scenario})
            continue
        stats['scenario_clock_match'] += 1
        record('scenario_' + scenario['origin'], index, scenario, frame, end, round_row, contact=contact)

    for side, track in sides.items():
        for index, mark in enumerate(track.rows.get('marks', [])):
            frame = mark[0]
            round_row = round_for(rounds, frame)
            if round_row is None:
                stats['mark_outside_round'] += 1
                continue
            # A mark is attached to a source side. Its actor is not inferred.
            record('mark_' + mark[1], index, {'marked_side': side, 'mark': mark}, frame, frame, round_row)

    for index, combo in enumerate(observations['combos']['source'] or []):
        if combo['player'] not in assigned_sides:
            continue
        estimated = [(combo[k] - timeline_offset) * fps for k in ('startSeconds', 'endSeconds')]
        start, end = map(round, estimated)
        round_row = round_for(rounds, start)
        if (round_row is None or round_row['round'] != combo['round']
                or not start <= end <= round_row['endFrame']
                or any(abs(value - round(value)) > .061 for value in estimated)):
            stats['combo_clock_conflict'] += 1
            continue
        record('combo_source_candidate', index, combo, start, end, round_row, combo['player'])

    return {'replay_id': identity['replay_id'], 'assignments': assignments,
            'rounds': rounds, 'source_first_round_capture_frame': base,
            'source_report_offset_seconds': report_offset, 'source_capture_offset_seconds': timeline_offset,
            'native_frame_alignment_verified': False, 'game_build_verified': False,
            'game_timer_available': scenarios.get('available', {}).get('gt'),
            'counts': dict(stats), 'discrepancies': discrepancies}, result


def selected_tracks(root):
    ranked = root / 'ranked'
    database = ranked / 'ranked.sqlite3'
    require(database.is_file(), 'missing ranked database')
    with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        refs = defaultdict(list)
        for character, rid, sides_json in db.execute('SELECT * FROM ranked_refs ORDER BY replay_id,character'):
            assigned = json.loads(sides_json)
            require(len(assigned) == 1, 'invalid ranked account assignment')
            for account, side in assigned.items():
                refs[rid].append({'character': character, 'account': account, 'side': side})
        expected = {row[0] for row in db.execute('SELECT replay_id FROM ranked_tracks')}
        tracks = db.execute('''SELECT t.replay_id,t.source_sha,t.parser_sha,t.payload_sha,t.observations_zlib,
                s.path,s.url,s.received_utc,r.source_sha256,r.row_json
                FROM ranked_tracks t JOIN sources s ON s.sha256=t.source_sha
                JOIN reports r ON r.replay_id=t.replay_id ORDER BY t.replay_id''').fetchall()
    require(len(tracks) == len(expected) and set(refs) == expected == {row[0] for row in tracks}, 'ranked references and tracks differ')
    parser_sha = digest(Path(import_sfstats.__file__).read_bytes())
    return refs, tracks, parser_sha


def checked_track(row, assignments, parser_sha):
    rid, sha, version, payload_sha, payload, path, url, received, report_sha, report_row = row
    report = json.loads(report_row)
    require(sha == report_sha and report['source_complete'] and not report.get('conflicting_source_hashes'),
            'selected report no longer complete')
    require(digest(payload) == payload_sha, 'stored track hash mismatch')
    doc = json.loads(zlib.decompress(payload))
    # Revalidate the original bytes and parser provenance, as
    # materialize() does before consuming a cached trajectory.
    raw = read_local(Path(path))
    require(digest(raw) == sha and doc['source']['sha256'] == sha and doc['identity']['replay_id'] == rid,
            'source or replay hash mismatch')
    checked_url = urlsplit(url)._replace(query='', fragment='').geturl() if url else None
    require(version == digest(encode([parser_sha, checked_url, received]).encode()),
            'stored parser version mismatch')
    for ref in assignments:
        side = ref['side']
        if side is not None:
            require(integer(side) in (1, 2) and SFSTATS_CHARACTERS[doc['identity']['players'][side - 1]['source_character_id']]
                    == ref['character'], 'account side/character conflict')
    return doc, raw


def run(root):
    ranked = root / 'ranked'
    refs, tracks, parser_sha = selected_tracks(root)
    audit = {'schema': SCHEMA, 'scope': 'selected ranked tracks; source observations only',
             'source_clock_scope': 'capture = report frame + first-round capture start; video seconds estimated from source fps and offset',
             'state_scope': 'source rows with their observation indices; no interpolation or native conversion',
             'limitations': ['Source frame/seconds agreement does not certify native simulation or game timer.',
                             'No feasibility, counter option, hit-confirm intent, frame advantage, exact distance or success rate is established.',
                             'Scenario options/outcomes and marks are source interpretations. Raw action and resource values remain source units.'],
             'track_count': len(tracks), 'reference_count': sum(map(len, refs.values())), 'replays': [], 'failures': []}
    totals = Counter()
    cohorts = defaultdict(Counter)
    snapshot = []
    with tempfile.NamedTemporaryFile(dir=ranked, delete=False) as temp:
        temporary = Path(temp.name)
    try:
        with temporary.open('wb') as stream, gzip.GzipFile(fileobj=stream, mode='wb', mtime=0, filename='') as zipped:
            for row in tracks:
                rid, sha, _, payload_sha, _, path, *_ = row
                try:
                    doc, _ = checked_track(row, refs[rid], parser_sha)
                    summary, replay_clips = clips(doc, refs[rid])
                    summary.update(source_sha256=sha, track_sha256=payload_sha, source_path=path)
                except (OSError, ValueError, TypeError, KeyError, IndexError, zlib.error) as exc:
                    audit['failures'].append({'replay_id': rid, 'reason': str(exc)})
                    continue
                for clip in replay_clips:
                    clip.update(replay_id=rid, source_sha256=sha, track_sha256=payload_sha)
                    zipped.write((encode(clip) + '\n').encode())
                audit['replays'].append(summary)
                totals.update(summary['counts'])
                snapshot.append([rid, sha, payload_sha, refs[rid]])
                for ref in refs[rid]:
                    cohorts[ref['character']]['replays'] += 1
                    cohorts[ref['character']]['resolved_side'] += ref['side'] is not None
        # Bind the summary to the exact clip generation. Readers can verify its
        # digest and compare each source hash with a later ranking refresh.
        clip_hash = hashlib.sha256()
        with temporary.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                clip_hash.update(chunk)
        clip_sha = clip_hash.hexdigest()
        destination = ranked / ('decision-clips-' + clip_sha[:16] + '.jsonl.gz')
        os.replace(temporary, destination)
        audit.update(counts=dict(totals), characters={k: dict(v) for k, v in sorted(cohorts.items())},
                     clip_file=destination.name, clip_sha256=clip_sha,
                     audited_snapshot_sha256=digest(encode(snapshot).encode()))
        save(ranked / 'decision-audit.json', (json.dumps(audit, ensure_ascii=False, indent=2) + '\n').encode())
        return {'track_count': len(tracks), 'audited': len(audit['replays']), 'reference_count': audit['reference_count'],
                'counts': dict(totals), 'failed': audit['failures'], 'clip_file': str(destination)}
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    result = run(args.root.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result['failed']))


if __name__ == '__main__':
    raise SystemExit(main())
