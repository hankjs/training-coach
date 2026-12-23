"""Compile matched non-KO resource use from local, audited SFStats tracks.

Source action IDs stratify observations only. Neither input bindings nor damage
estimates are exported. Spending before the first damage frame isn't observed.
"""
import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from statistics import mean
import zlib

from .archive_io import save
from .ranked_decisions import SCHEMA, SideTrack, require

OUTPUT = Path(__file__).resolve().parents[1] / 'reframework/autorun/FootworkCoach/match_tradeoff_data.lua'


def losses(track, field, start, end):
    frames = track.frames[field]
    rows = track.rows[field]
    first = bisect_left(frames, start)
    require(first > 0, 'missing pre-contact state')
    return [rows[i-1][1] - rows[i][1] for i in range(first, bisect_right(frames, end))]


def samples(obs, actors):
    timeline = obs['timeline']['source']
    rounds = timeline['rounds']
    require(timeline['fps'] == 60 and timeline['truncated'] is False, 'incomplete or unexpected timeline')
    tracks = {p['player']: SideTrack(p, rounds[0]['startFrame'], rounds[-1]['endFrame'])
              for p in timeline['players']}
    for combo in obs['combos']['source'] or []:
        side = combo['player']
        if side not in actors:
            continue
        me, opp = tracks[side], tracks[3-side]
        ticks = [(combo[key] - timeline['frameOffsetSeconds']) * 60 for key in ('startSeconds', 'endSeconds')]
        start, end = map(round, ticks)
        segment = rounds[combo['round']]
        if (segment['round'] != combo['round'] or not segment['startFrame'] < start <= end <= segment['endFrame']
                or any(abs(t-round(t)) > .061 for t in ticks)):
            continue
        if not any(f == start and mark in ('punishCounter', 'whiffPunish')
                   for f, mark, *_ in me.rows.get('marks', [])):
            continue
        damage = losses(opp, 'hp', start, end)
        if (opp.latest('hp', start)[0] != start or len(damage) < 2 or min(damage) <= 0
                or sum(damage) != combo['damage'] or opp.latest('hp', end)[1] <= 0
                or losses(me, 'hp', start, end)):
            continue
        corner = any(a <= start <= b for a, b, *_ in opp.rows['cornered'])
        group = (*actors[side], me.latest('actions', start)[1], corner)
        for name, field, minimum, high, maximum, spend in (
                ('drive', 'drive', 30000, 50000, 60000, 29000),
                ('sa', 'super', 10000, 30000, 30000, 10000)):
            changes = losses(me, field, start, end)
            balance = me.latest(field, start-1)[1]
            if minimum <= balance <= maximum:
                # Gain during the route must not erase a spend.
                yield name, group, balance >= high, sum(v for v in changes if v > 0) >= spend


def aggregate(events):
    buckets = defaultdict(lambda: defaultdict(lambda: ([], [])))
    for name, group, high, spent in events:
        buckets[name][group][high].append(spent)
    result = {}
    for name in ('drive', 'sa'):
        paired = [sides for sides in buckets[name].values() if all(sides)]
        require(paired, 'no matched groups for ' + name)
        result[name] = dict(groups=len(paired), **{
            key: mean(mean(pair[i]) for pair in paired) for i, key in enumerate(('low', 'high'))})
    return result


def iter_tracks(root, audit):
    """Yield digest-checked observations and side -> (character, style). Exhaust for completeness."""
    index = json.loads(audit)
    refs = {row['replay_id']: row for row in index['replays']}
    require(index['schema'] == SCHEMA and len(refs) == len(index['replays']) == index['track_count'],
            'invalid replay audit')
    keys = {r: (row['source_sha256'], row['track_sha256']) for r, row in refs.items()}
    actors = defaultdict(dict)
    with closing(sqlite3.connect((root/'controls.sqlite3').resolve().as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        require(keys == {r: (s, t) for r, s, t in db.execute(
            'SELECT replay_id, source_sha, payload_sha FROM control_replays')}, 'stale controls')
        for r, side, char, style in db.execute(
                'SELECT replay_id, side, character, source_mode FROM control_sides '
                'WHERE qualified=1 AND cohort_side_verified=1'):
            require(side not in actors[r] and style in ('classic', 'modern') and
                    any(a['side'] == side and a['character'] == char for a in refs[r]['assignments']),
                    'wrong control assignment')
            actors[r][side] = (char, style)
    with closing(sqlite3.connect((root/'ranked.sqlite3').resolve().as_uri()+'?mode=ro', uri=True)) as db:
        for r, src, data in db.execute('SELECT replay_id,source_sha,observations_zlib FROM ranked_tracks'):
            require(keys.pop(r, None) == (src, sha256(data).hexdigest()), 'track digest mismatch')
            require(set(actors[r]) == {a['side'] for a in refs[r]['assignments'] if a['side'] in (1, 2)},
                    'incomplete controls')
            doc = json.loads(zlib.decompress(data))
            require(doc['identity']['replay_id'] == r, 'wrong track identity')
            yield doc['observations'], actors[r]
    require(not keys, 'missing tracks')


def compile_snapshot(root):
    audit = (root / 'decision-audit.json').read_bytes()
    count = json.loads(audit)['track_count']
    rates = aggregate(event for obs, actors in iter_tracks(root, audit) for event in samples(obs, actors))
    lines = ['-- Generated by tools/compile_ranked_tradeoffs.py. Non-KO matched resource use only.',
             f'-- {count} tracks. Audit SHA256: {sha256(audit).hexdigest()}',
             '-- Drive [3,5) / [5,6], SA [1,3) / full. Equal weight per matched group.', 'return {']
    for name, rate in rates.items():
        lines.append('    %s={low=%.9f, high=%.9f, groups=%d},' %
                     (name, rate['low'], rate['high'], rate['groups']))
    return '\n'.join([*lines, '}', ''])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--out', type=Path, default=OUTPUT)
    args = parser.parse_args()
    save(args.out, compile_snapshot(args.root).encode())
