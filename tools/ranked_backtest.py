"""Offline regression of route ranking given a recorded grounded normal onset.

Exclude the route/expense training replays. No inferred hurtboxes, native
timing, hit confirmation, input injection or counterfactual game outcomes.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from .audit_shared_combos import report_jobs
from .compile_ranked_normals import ROOT, NORMALS, normal_choice, read_normals
from .ranked_decisions import SideTrack, require
from .ranked_store import import_bytes, read_local


def holdout(jobs, audit):
    training = {r['replay_id']: r['source_sha256'] for r in audit['replays']}
    require(len(training) == len(audit['replays']) == audit['track_count'] > 0, 'invalid quota')
    selected = []
    for job in jobs:
        rid, _, digest, raw, mode = job
        info = json.loads(raw)
        if mode != 'ranked' or not info['source_complete'] or info.get('conflicting_source_hashes'):
            continue
        if rid in training:
            require(training.pop(rid) == digest, 'training source changed')
        else:
            selected.append(job)
    require(not training and selected, 'incomplete split')
    return selected


def cases(doc, tables):
    obs = doc['observations']
    timeline = obs['timeline']['source']
    rounds = timeline['rounds']
    first, last = rounds[0]['startFrame'], rounds[-1]['endFrame']
    require(timeline['fps'] == 60 and timeline['truncated'] is False, 'invalid timeline')
    offset = doc['clocks']['report_events']['video_offset_seconds_raw']
    require(abs(first / 60 + timeline['frameOffsetSeconds'] - offset) <= .001, 'clock mismatch')
    tracks = {p['player']: SideTrack(p, first, last) for p in timeline['players']}
    actors = {p['side']: (p['source_character_id'], p['source_controls']) for p in doc['identity']['players']}
    actions = obs['actions']['source']['events']
    counts = Counter((a['player'], a['frame']) for a in actions)
    for a in actions:
        side, frame = a['player'], a['frame']
        if a['mechanic'] != 'normal' or counts[side, frame] != 1:
            continue
        if abs(a['seconds'] - (frame / 60 + offset)) > .001:
            continue
        cid, style = actors[side]
        tick = first + frame
        if style not in ('classic', 'modern') or not any(
                r['round'] == a['round'] and r['startFrame'] <= tick <= r['endFrame'] for r in rounds):
            continue
        states = {str(i): {str(tick): t.state(tick)} for i, t in tracks.items()}
        clip = dict(source=a, actor_side=side, anchor_capture_frame=tick, states_at_capture_frames=states)
        choice = normal_choice(clip, actors[side], tables)
        if not choice or choice[1] != 'ground':
            continue
        me, foe = states[str(side)][str(tick)], states[str(3-side)][str(tick)]
        if not (me['drive'] and me['super'] and foe['hp']) or me['burnout']:
            continue
        drive, sa, hp = me['drive'][1], me['super'][1], foe['hp'][1]
        if all(type(n) is int for n in (drive, sa, hp)) and 0 <= drive <= 60000 and 0 <= sa <= 30000 and hp > 0:
            yield cid, style, choice[0], choice[3], drive, sa, hp


def scan(args):
    (rid, path, digest, raw, _), tables = args
    payload = read_local(Path(path))
    require(sha256(payload).hexdigest() == digest, 'changed report')
    doc = import_bytes(payload)
    require(doc['identity']['replay_id'] == rid and json.loads(raw)['character_ids'] ==
            [p['source_character_id'] for p in doc['identity']['players']], 'identity mismatch')
    return list(cases(doc, tables))


def evaluate(rows):
    data = ''.join(' '.join(map(str, row)) + '\n' for row in rows)
    result = subprocess.run(['luajit', 'tools/ranked_backtest.lua'], cwd=ROOT, input=data,
                            text=True, stdout=subprocess.PIPE, check=True)
    lines = result.stdout.splitlines()
    require(len(lines) == len(rows), 'incomplete evaluation')
    return lines


def run(root):
    raw = (root/'decision-audit.json').read_bytes()
    for name in ('match_chain_data.lua', 'match_tradeoff_data.lua'):
        require('Audit SHA256: ' + sha256(raw).hexdigest() in NORMALS.with_name(name).read_text(),
                'training snapshot mismatch')
    jobs = holdout(report_jobs(root), json.loads(raw))
    tables = read_normals(NORMALS)
    with ProcessPoolExecutor(max_workers=4) as pool:
        groups = list(pool.map(scan, ((job, tables) for job in jobs), chunksize=5))
    rows = [row for group in groups for row in group]
    results = evaluate(rows)
    require(any(line != 'none' for line in results), 'no route coverage')
    return dict(replays=len(groups), with_onsets=sum(map(bool, groups)), onsets=len(rows),
                by_style={style: Counter(line for row, line in zip(rows, results) if row[1] == style)
                          for style in ('classic', 'modern')})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ranked', type=Path)
    print(json.dumps(run(parser.parse_args().ranked), indent=2))
