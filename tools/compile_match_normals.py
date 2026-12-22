"""Compile basic-normal candidates from the audited build-local training mapping.

Use the first complete observation per classic command. Project each original
strike rectangle relative to the start position, keeping separate rectangles.
Prefer native Modern observations when available. Use the source-reference
binding with Classic geometry only for unobserved keys.
"""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path

BUILD = 'steam-build:26450656'
CLASSIC = {'LP': 16, 'MP': 32, 'HP': 64, 'LK': 128, 'MK': 256, 'HK': 512}
MODERN = {'L': (16, '弱'), 'M': (128, '中'), 'H': (256, '强'),
          'd+L': (18, '2 + 弱'), 'd+M': (130, '2 + 中'), 'd+H': (258, '2 + 强')}


def modern_bindings(curriculum, cid):
    character = curriculum['characters'][curriculum['by_id'][str(cid)]]
    candidates = collections.defaultdict(set)
    for row in character['moves']:
        if not row.get('ground_normal') or row.get('modern_status') != 'listed' or not row.get('modern'):
            continue
        for source in row['modern'].split(' / '):
            if source not in MODERN:
                continue
            mask, route = MODERN[source]
            n = row['notation']
            if (n[:1] in ('5', '2') and n[1:] in CLASSIC and route in row['modern_routes']
                    and (n[0] == '2') == (mask % 16 == 2)):
                candidates[mask].add(n)
    bindings = {next(iter(v)): mask for mask, v in candidates.items() if len(v) == 1}
    assert set(bindings.values()) == {mask for mask, _ in MODERN.values()}, cid
    return bindings


def rounded_rect(box, origin, facing):
    sign = 1 if facing else -1
    endpoints = sorted((sign * (box['left'] - origin['x']), sign * (box['right'] - origin['x'])))
    # Inward rounding preserves measured geometry to the millinative unit.
    return [math.ceil(endpoints[0] * 1000) / 1000, math.floor(endpoints[1] * 1000) / 1000,
            math.ceil((box['bottom'] - origin['y']) * 1000) / 1000,
            math.floor((box['top'] - origin['y']) * 1000) / 1000]


def compile_data(root, mapping_path, knowledge):
    mapping = json.loads(mapping_path.read_bytes())
    assert mapping['build'] == BUILD
    measured, fingerprint = {}, None
    if 'modern_direct' in mapping:
        if __package__:
            from .modern_normal_audit import verified_modern
        else:
            import sys
            sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            from tools.modern_normal_audit import verified_modern
        measured, fingerprint = verified_modern(root, mapping)
    curriculum = json.loads(knowledge.read_bytes())['curriculum']
    source_rows = collections.defaultdict(list)
    for row in mapping['mappings']:
        cid = row['character']
        command = row['command']
        if cid == 32 or row['style'] != 'classic' or row['jump_direction'] is not None:
            continue
        if command.removeprefix('2+') not in CLASSIC:
            continue
        assert row['consistent'] and len(row['mask_action_pairs']) == 1
        obs = next(o for o in row['observations'] if o['complete_clean_trace'] and o['kind'] == 'normals')
        source_rows[obs['file']].append((row, obs))
    by_char = collections.defaultdict(list)
    for file, rows in source_rows.items():
        payload = (root / 'raw' / file).read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        assert all(o['sha256'] == digest for _, o in rows)
        frames = json.loads(payload)['frames']
        for row, obs in rows:
            cid, command = row['character'], row['command']
            mask, action = row['mask_action_pairs'][0]
            crouch = command.startswith('2+')
            assert mask == CLASSIC[command.removeprefix('2+')] + 2 * crouch
            before = frames[obs['source_index'] - 1]['players'][1]
            start = frames[obs['source_index']]['players'][1]
            active = frames[obs['source_index'] + obs['first_strike_frame']]['players'][1]
            assert obs['slot'] == 2 and obs['facing_right'] is False
            assert before['character'] == start['character'] == active['character'] == cid
            assert before['state_name'] in (('SIT',) if crouch else ('FOOTWORK', 'STAND'))
            assert before['style'] == start['style'] == active['style'] == 'classic'
            assert before['facing_right'] == start['facing_right'] == active['facing_right'] is False
            assert start['action_id'] == action and start['input_relative'] == mask and start['action_frame'] == 0
            assert active['state_name'] == 'ATCK' and active['boxes']['complete'] and active['boxes']['errors'] == 0
            rects = [rounded_rect(box, before, start['facing_right']) for box in active['boxes']['strike']]
            assert rects and all(r[0] < r[1] and r[2] < r[3] for r in rects)
            notation = command.replace('2+', '2') if crouch else '5' + command
            modern = modern_bindings(curriculum, cid).get(notation, 0)
            by_char[cid].append((mask, action, obs['first_strike_frame'] + 1, modern, rects, row['name']))
    assert set(by_char) == set(range(1, 23)) | set(range(25, 32))
    lines = ['-- Generated from the build-local normal mapping, using first effective-frame strike rectangles.',
             '-- Reproduce with tools/compile_match_normals.py. Modern keys are source candidates only.',
             '-- Native coordinates relative to the pre-input start. Classic: slot 2, facing left, standing or settled crouch.',
             '-- Each row: Classic mask, observed action, first strike startup, candidate Modern mask (0 if absent), rectangles.',
             '-- Mapping motion index: '+mapping['motion_index_version'],
             'return {build='+repr(BUILD)+', characters={']
    if measured:
        lines[1] = f'-- Modern training: {len(measured)} keys, 1P facing right from neutral. Sorted SHA digest {fingerprint}'
        lines.insert(4, '-- Optional field 6: Modern onset action, startup, rectangles. Missing uses Classic reference.')
    def seq(values):
        return '{'+','.join(seq(v) if isinstance(v,list) else str(v) for v in values)+'}'
    for cid, rows in sorted(by_char.items()):
        assert len(rows) == 12 and len({r[0] for r in rows}) == 12 and len({r[3] for r in rows if r[3]}) == 6
        lines.append(f'    [{cid}]={{ -- {rows[0][-1]}')
        for row in sorted(rows):
            native = measured.pop((cid, row[3]), None)
            lines.append('        '+seq(list(row[:-1])+([native] if native else []))+',')
        lines.append('    },')
    assert not measured, 'unbound Modern measurement'
    lines.append('}}')
    return '\n'.join(lines)+'\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('mapping', type=Path)
    parser.add_argument('knowledge', type=Path)
    parser.add_argument('output', type=Path)
    a = parser.parse_args()
    a.output.write_text(compile_data(a.root, a.mapping, a.knowledge))


if __name__ == '__main__':
    main()
