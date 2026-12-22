"""Reconcile published battle timelines and identify ambiguous post-update overlaps."""
import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from .archive_io import digest, encode, save
from .battle_index import observations
from .motion_index import SCALE, require


def world(player, boxes):
    for left, right, bottom, top, _ in boxes:
        if not player['right_facing']:
            left, right = -right, -left
        yield (left + player['x'], right + player['x'], bottom + player['y'], top + player['y'])


def intersections(source, target, shapes):
    strike, hurt = source['strike'], target['hurt']
    if strike is None or hurt is None:
        return None
    pairs = []
    for i, (l, r, b, t) in enumerate(world(source, shapes[strike])):
        for j, (x, y, z, w) in enumerate(world(target, shapes[hurt])):
            width, height = min(r, y)-max(l, x), min(t, w)-max(b, z)
            if min(width, height) >= 0:
                pairs.append([i, j, width, height])
    return pairs


def check(frames, opponent, count):
    require(len(frames) == count and count > 0, 'wrong frame count')
    start = frames[0][0]['source_frame']
    for i, pair in enumerate(frames):
        for j, p in enumerate(pair):
            require((p['idx'], p['side'], p['source_frame'], p['character']) ==
                    (i, j+1, start+i, (32, opponent)[j]), 'timeline or fighter changed')
            require(p['state'] and p['action'] is not None and p['action_frame'] is not None,
                    'missing action state')
            if i:
                require(p['loss'] == max(0, frames[i-1][j]['hp'] - p['hp']), 'loss mismatch')


def trajectory(frames, start, side, action, shapes):
    """Only use uninterrupted whiffs with a measured exit and complete boxes."""
    if frames[start][side]['state'] != 'ATCK':
        return None
    track = []
    x = frames[start-1][side]['x']
    for pair in frames[start:]:
        p = pair[side]
        if p['action'] != action or p['state'] != 'ATCK':
            return tuple(track) if any(shapes[v[2]] for v in track) else None
        if (p['action_frame'] != len(track) or p['right_facing'] != 1-side
                or p['hurt'] is None or p['strike'] is None or p['hitstop']
                or p['hitstun'] or p['blockstun'] or p['loss']):
            return None
        track.append((p['x']-x, p['y'], p['strike'], p['hurt']))


def scan(left, right, gap, delay, shapes):
    """Return first candidate during concurrent actions, offset from P2 startup."""
    for t in range(max(0, delay), min(len(right), len(left)+delay)):
        a, b = left[t-delay], right[t]
        p = dict(x=a[0], y=a[1], right_facing=True, strike=a[2], hurt=a[3])
        q = dict(x=b[0]+gap, y=b[1], right_facing=False, strike=b[2], hurt=b[3])
        if intersections(p,q,shapes) or intersections(q,p,shapes):
            return [t, len(intersections(p,q,shapes)), len(intersections(q,p,shapes))]
    return None


def timing(tracks, controls, shapes):
    result = []
    for (opponent, action, mask, resources), variants in tracks.items():
        if len(variants) != 1:
            continue
        (left, sources), = variants.items()
        if len(sources) < 2:
            continue
        for fighter, sweep, gap, right, sha, initial in controls:
            if opponent != fighter or resources != initial:
                continue
            offsets = range(1-len(left), len(right))
            result.append(dict(opponent=fighter, action=action, mask=mask, sweep=sweep, gap=gap,
                               left_sources=sources, right_source=sha, left_exit=len(left), right_exit=len(right),
                               first=[[lag, scan(left,right,gap,lag,shapes)] for lag in offsets]))
    return result


def review(db, meta):
    shapes = {key: json.loads(rects) for key, rects in db.execute('SELECT * FROM shapes')}
    moves = {key: (character, action) for key, character, action in db.execute('SELECT * FROM moves')}
    totals = defaultdict(Counter)
    events = []
    tracks = defaultdict(lambda: defaultdict(list))
    controls = []
    for cid, sha, file, opponent, count, build in db.execute("""
            SELECT id,sha,file,opponent,frames,build FROM captures JOIN battles ON id=capture
            ORDER BY opponent!=10,opponent,id"""):
        require(build == meta['build'], 'mixed builds')
        stats = totals[opponent]
        rows = db.execute('SELECT * FROM samples WHERE capture=? ORDER BY idx,side', (cid,))
        frames = list(zip(rows, rows, strict=True))
        check(frames, opponent, count)
        stats.update(battles=1, frames=count)
        indexed = db.execute('SELECT * FROM contacts WHERE capture=? ORDER BY idx,target', (cid,))
        trial = db.execute("""SELECT kind,result,press_idx,anchor_idx,p1_action,p2_action
                              FROM battle_detail WHERE capture=?""", (cid,)).fetchone()
        require(trial is not None, 'missing battle anchor')
        experiment, result, press, anchor, own, other = trial
        if (experiment,result) in (('measure','miss'), ('counter','unanswered')):
            side = int(experiment == 'counter')
            start = anchor if side else press
            require(start > 0, 'missing initial frame')
            a,b = frames[start-1]
            initial = tuple(p[k] for p in (a,b) for k in ('hp','drive','super','y','right_facing'))
            track = trajectory(frames,start,side,other if side else own,shapes)
            if track and a['right_facing'] and not b['right_facing'] and a['x'] < b['x']:
                if side:
                    controls.append((opponent,other,b['x']-a['x'],track,sha,initial))
                else:
                    tracks[opponent,own,frames[start][0]['input_relative'],initial][track].append(sha)
        previous = {}
        for (idx, side, kind, trade), e in zip(observations(frames), indexed, strict=True):
            require((idx, side, kind, trade) == (e['idx'], e['target'], e['kind'], e['trade_candidate']),
                    'contact mismatch')
            src, dst = frames[idx][2-side], frames[idx][side-1]
            before = frames[idx-1][side-1]
            for key, player in [('source_action', src), ('prior_action', before), ('reaction', dst)]:
                require(moves[e[key]] == (player['character'], player['action']), 'action mismatch')
            flags = [dict(r) for r in db.execute(
                'SELECT * FROM signals WHERE capture=? AND idx=? ORDER BY side', (cid, idx))]
            missing = len(flags) != 2 or any(r[k] is None for r in flags for k in
                ('counter_dm_flag', 'counter_fw_flag', 'counter_trg', 'trade_dm_flag', 'sp_armor'))
            pairs = intersections(src, dst, shapes)
            earlier = previous.get(side)
            previous[side] = idx
            stats.update(contacts=1, missing_flags=int(missing), repeated_target=int(earlier is not None),
                         unknown_boxes=int(pairs is None), multiple_pairs=int(bool(pairs) and len(pairs)>1),
                         trade_candidates=int(trade), no_overlap=int(pairs == []))
            events.append(dict(capture=cid, sha=sha, file=file, opponent=opponent, idx=idx,
                               source_frame=src['source_frame'], target=side, kind=kind,
                               trade_candidate=trade, previous_same_target=earlier,
                               before=[dict(p) for p in frames[idx-1]], at=[dict(p) for p in frames[idx]],
                               flags=flags, missing_flags=missing, pairs=pairs,
                               next_frame=[dict(p) for p in frames[idx+1]] if idx+1<count else None))
    for key in ('battles', 'contacts'):
        require(sum(s[key] for s in totals.values()) == meta['counts'][key], 'index count mismatch')
    return dict(timing_predictions=timing(tracks, controls, shapes),
                timing_scope='[P1 delay relative to P2, first [P2 frame, P1 pairs, P2 pairs] or null] '
                             'during concurrent actions only. Independent tracks, no push or resolution.',
                index=meta, by_opponent=dict(totals), events=events, scale=SCALE,
                scope='Post-update strike/hurt pairs [indices, width, height] in fixed units. '
                      'Repeated targets, flags and overlaps do not identify hitboxes or confirm combos.')


def run(root):
    out = root/'derived'
    paths = [out/'battle-index.json', out/'motion-index.json']
    headers = [p.read_bytes() for p in paths]
    meta, motion = map(json.loads, headers)
    require(all(meta[k] == motion[k] for k in ('build', 'file')) and motion['scale'] == SCALE,
            'index generation mismatch')
    db = sqlite3.connect((root/meta['file']).as_uri()+'?mode=ro', uri=True)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA mmap_size=536870912')
        db.execute('BEGIN')
        report = review(db, meta)
    finally:
        db.close()
    require(headers == [p.read_bytes() for p in paths], 'publication changed')
    report['tool'] = digest(Path(__file__).read_bytes())
    name = 'contact-review-'+Path(meta['file']).stem+'-'+meta['version'][:12]+'.json'
    save(out/name, encode(report).encode())
    print(len(report['timing_predictions']), 'timing predictions')
    print(name, sum(report['by_opponent'].values(), Counter()), report['by_opponent'].get(10))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    run(parser.parse_args().archive.resolve())
