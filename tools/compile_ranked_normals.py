"""Compile anonymized ranked normal preferences from an audited local snapshot.

Labels and action IDs must agree with the build-local measured normal table.
The counts describe observed choices in source clips, not hit rates, native
inputs, execution success, or proof of a combo.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile

from .compile_match_normals import BUILD, CLASSIC, MODERN
from .cpu_match_audit import require

ROOT = Path(__file__).resolve().parents[1]
NORMALS = ROOT / 'reframework/autorun/FootworkCoach/match_normal_data.lua'
OUTPUT = NORMALS.with_name('match_ranked_data.lua')
ROSTER = ROOT / 'tools/training_roster.json'
SCENES = ('ground', 'air', 'confirm')
STYLES = ('classic', 'modern')
CLASSIC_LABELS = {prefix + button: mask + direction
                  for prefix, direction in (('5', 0), ('2', 2))
                  for button, mask in CLASSIC.items()}
MODERN_MASKS = {mask for mask, _ in MODERN.values()}


def read_normals(path, luajit='luajit'):
    """Load the trusted generated project table using its actual Lua schema."""
    lua = '''local d=assert(loadfile(os.getenv('FOOTWORK_RANKED_NORMALS')))()
print(d.build)
for cid,rows in pairs(d.characters) do
  for _,row in ipairs(rows) do
    print(cid,row[1],row[2],row[4],row[6] and row[6][1] or 0)
  end
end'''
    result = subprocess.run([luajit, '-'], input=lua, text=True, check=True,
                            capture_output=True, env={**os.environ, 'FOOTWORK_RANKED_NORMALS': str(path)})
    build, *lines = result.stdout.splitlines()
    require(build == BUILD, 'normal table build mismatch')
    classic, modern = defaultdict(dict), defaultdict(dict)
    for line in lines:
        cid, mask, action, modern_mask, modern_action = map(int, line.split())
        require(cid > 0 and mask in CLASSIC_LABELS.values() and action > 0 and mask not in classic[cid],
                'invalid classic normal table')
        classic[cid][mask] = action
        if modern_action:
            require(modern_mask in MODERN_MASKS and modern_action > 0
                    and modern_mask not in modern[cid], 'invalid measured modern normal table')
            modern[cid][modern_mask] = modern_action
    require(classic, 'empty normal table')
    return classic, modern


def measured_mask(tables, cid, style, label, action):
    if type(action) is not int or not isinstance(label, str):
        return None
    classic, modern = tables
    mask = CLASSIC_LABELS.get(label)
    if mask is None or classic.get(cid, {}).get(mask) != action:
        return None
    if style == 'classic':
        return mask
    # Some measured Modern actions differ from the Classic row's candidate.
    # Match only a unique actual Modern onset with the same standing/crouch
    # direction; a reference-only row is absent from this mapping.
    candidates = [m for m, a in modern.get(cid, {}).items() if a == action and m % 16 == mask % 16]
    return candidates[0] if len(candidates) == 1 else None


def state_at(clip, side, tick):
    return clip.get('states_at_capture_frames', {}).get(str(side), {}).get(str(tick), {})


def active_spans(state, field, tick):
    spans = state.get(field)
    if not isinstance(spans, list) or any(not isinstance(span, list) or len(span) < 2
            or any(type(x) is not int for x in span[:2]) or not span[0] <= tick <= span[1]
            for span in spans):
        return None
    return spans


def normal_choice(clip, actor, tables):
    src = clip['source']
    if src.get('confidence') != 'high' or src.get('labelConfidence') != 'high':
        return None
    label = src.get('label')
    if not isinstance(label, str) or label not in CLASSIC_LABELS or src.get('detail') != ('crouch' if label[0] == '2' else 'stand'):
        return None
    tick, side = clip['anchor_capture_frame'], clip['actor_side']
    me, foe = state_at(clip, side, tick), state_at(clip, 3-side, tick)
    # The source action onset, not an action segment observed partway through.
    if me.get('actions', [])[:2] != [tick, src['actionId']]:
        return None
    mask = measured_mask(tables, *actor, label, src['actionId'])
    if mask is None or active_spans(me, 'airborne', tick) != [] or active_spans(me, 'stun', tick) != []:
        return None
    air, stun = active_spans(foe, 'airborne', tick), active_spans(foe, 'stun', tick)
    if air is None or stun is None:
        return None
    if stun:
        # Independent source hit-origin option is needed before using a
        # hitstun action as a confirm preference.
        scene = 'hitstun' if not air and all(len(s) >= 3 and s[2] == 'hit' for s in stun) else None
    else:
        scene = 'air' if air else 'ground'
    if scene is None:
        return None
    return mask, scene, label, src['actionId']


def hit_option(clip):
    """Return an explicit hit-origin attack option, bound by its source delay."""
    src = clip['source']
    opt = src.get('attackerOption')
    if not isinstance(opt, dict) or opt.get('moveClass') != 'normal':
        return None
    stance = opt.get('stance')
    button, move, delay = opt.get('button'), opt.get('move'), opt.get('delay')
    if (stance not in ('stand', 'crouch') or not isinstance(button, str) or button not in CLASSIC
            or type(move) is not int or type(delay) is not int or delay < 0):
        return None
    tick = clip['anchor_capture_frame'] + delay
    side = src['attacker']
    contact = src.get('contactFrame')
    label = ('5' if stance == 'stand' else '2') + button
    previous_stun = active_spans(state_at(clip, 3-side, contact), 'stun', contact) if type(contact) is int else None
    hit = (opt.get('option') == 'strike' and type(contact) is int and contact < tick
           and previous_stun and any(len(s) >= 3 and s[2] == 'hit' and tick <= s[1]
                                     for s in previous_stun))
    key = (clip['replay_id'], clip['round'], side, tick)
    return key, label, move, bool(hit)


def compile_clips(clips, replays, players, tables):
    """Only aggregate verified source choices. No future outcome fields are used."""
    choices = defaultdict(list)
    hit_choices = defaultdict(set)
    counts, indexes, stats = Counter(), set(), Counter()
    for clip in clips:
        ident, kind = clip['replay_id'], clip['kind']
        replay = replays[ident]
        require(all(clip[k] == replay[k] for k in ('source_sha256', 'track_sha256')), 'clip source mismatch')
        counts[kind] += 1
        src, tick = clip['source'], clip['anchor_capture_frame']
        if kind.startswith(('scenario_', 'action_')):
            index = (ident, kind.split('_')[0], clip['source_index'])
            require(type(index[2]) is int and index[2] >= 0 and index not in indexes, 'duplicate or invalid source index')
            indexes.add(index)
        if kind.startswith('scenario_'):
            require(kind == 'scenario_' + src['origin'] and {src['attacker'], src['defender']} == {1, 2}
                    and src['frame'] == tick and src['round'] == clip['round'], 'scenario binding differs')
            if kind == 'scenario_hit':
                option = hit_option(clip)
                if option:
                    key, label, move, hit = option
                    hit_choices[key].add((label, move, hit))
        if not kind.startswith('action_'):
            continue
        side = clip['actor_side']
        require(src['player'] == side and kind == 'action_' + src['mechanic'] and src['round'] == clip['round']
                and tick == src['frame'] + replay['source_first_round_capture_frame'], 'action binding differs')
        require(state_at(clip, side, tick)['actions'][1] == src['actionId'], 'source action differs')
        actor = players[ident, side]
        if kind == 'action_normal':
            choice = normal_choice(clip, actor, tables)
            choices[ident, clip['round'], side, tick].append((actor, choice))
    games = defaultdict(set)
    for key, same_tick in choices.items():
        if len(same_tick) != 1 or same_tick[0][1] is None:
            stats['unmatched'] += len(same_tick)
            continue
        actor, (mask, scene, label, action) = same_tick[0]
        matches = hit_choices.get(key, set())
        if scene == 'hitstun':
            # Exact independent scenario option plus the same grounded normal
            # onset while source hitstun remains. Exclude disputed options.
            if matches != {(label, action, True)}:
                stats['unmatched_hitstun'] += 1
                continue
            scene = 'confirm'
        elif matches:
            # Source explicitly places this option after a hit. Do not count
            # post-hit choices as generic ground/air preferences.
            stats['post_hit_without_confirm_state'] += 1
            continue
        games[(*actor, scene, mask)].add(key[0])
        stats[scene] += 1
    return {key: len(ids) for key, ids in games.items()}, counts, stats


def compile_snapshot(root, roster, tables):
    audit = json.loads((root / 'decision-audit.json').read_bytes())
    require(audit['schema'] == 'footwork-coach.ranked-decisions.v1', 'unexpected audit schema')
    name = 'decision-clips-' + audit['clip_sha256'][:16] + '.jsonl.gz'
    require(name == audit['clip_file'], 'wrong clip filename')
    raw = (root / name).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == audit['clip_sha256'], 'clip digest mismatch')
    replays = {r['replay_id']: r for r in audit['replays']}
    require(len(replays) == len(audit['replays']) == audit['track_count'], 'replay count differs')
    players = {}
    with closing(sqlite3.connect((root / 'controls.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        sources = {ident: (sha, track) for ident, sha, track in db.execute(
            'SELECT replay_id,source_sha,payload_sha FROM control_replays')}
        require(sources == {i: (r['source_sha256'], r['track_sha256']) for i, r in replays.items()},
                'ranked sources differ, refresh both indexes')
        for ident, side, char, cid, style in db.execute(
                'SELECT replay_id,side,character,source_character_id,source_mode FROM control_sides '
                'WHERE qualified=1 AND cohort_side_verified=1'):
            require((ident, side) not in players and style in STYLES and cid in roster and roster[cid].lower() == char
                    and any(a['side'] == side and a['character'] == char for a in replays[ident]['assignments']),
                    'ranked side assignments differ')
            players[ident, side] = (cid, style)
    require(set(players) == {(i, a['side']) for i, r in replays.items() for a in r['assignments'] if a['side'] in (1, 2)},
            'incomplete control side assignments')
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
        weights, counts, stats = compile_clips(map(json.loads, f), replays, players, tables)
    require(dict(counts) == {k[6:]: v for k, v in audit['counts'].items() if k.startswith('clips_')}, 'clip counts differ')
    return weights, dict(tracks=len(replays), assigned_sides=len(players), clip_sha256=audit['clip_sha256'],
                         matched=dict(stats))


def render(roster, weights, metadata, table_sha):
    lines = ['-- Generated by tools/compile_ranked_normals.py. Distinct replay counts only.',
             f'-- Audited tracks: {metadata["tracks"]}; assigned sides: {metadata["assigned_sides"]}',
             f'-- Clip SHA256: {metadata["clip_sha256"]}', f'-- Normal table SHA256: {table_sha}',
             '-- Source choices with exact label/action binding; no execution or success claims.',
             "return {build='" + BUILD + "', characters={"]
    for cid in sorted(roster):
        lines.append(f'    [{cid}]={{ -- {roster[cid]}')
        for style in STYLES:
            groups = []
            for scene in SCENES:
                items = sorted((mask, n) for (c, s, p, mask), n in weights.items() if (c, s, p) == (cid, style, scene))
                groups.append(scene + '={' + ','.join(f'[{mask}]={n}' for mask, n in items) + '}')
            lines.append(f'        {style}={{' + ','.join(groups) + '},')
        lines.append('    },')
    return '\n'.join(lines + ['}}', ''])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ranked', type=Path)
    parser.add_argument('--normal-table', type=Path, default=NORMALS)
    parser.add_argument('--roster', type=Path, default=ROSTER)
    parser.add_argument('--out', type=Path, default=OUTPUT)
    parser.add_argument('--luajit', default='luajit')
    args = parser.parse_args()
    roster = {c['id']: c['name'] for c in json.loads(args.roster.read_bytes())['characters']}
    table_sha = hashlib.sha256(args.normal_table.read_bytes()).hexdigest()
    tables = read_normals(args.normal_table, args.luajit)
    weights, metadata = compile_snapshot(args.ranked, roster, tables)
    require(hashlib.sha256(args.normal_table.read_bytes()).hexdigest() == table_sha, 'normal table changed during compilation')
    data = render(roster, weights, metadata, table_sha)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=args.out.parent, delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(args.out)
    print(json.dumps({**metadata, 'weighted_options': len(weights), 'characters': len(roster)}, sort_keys=True))


if __name__ == '__main__':
    main()
