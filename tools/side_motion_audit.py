"""Summarize observed actors' rectangles by slot, facing and recorded condition."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing, ExitStack
import csv
import io
from itertools import groupby
import json
from pathlib import Path
import sqlite3
import tempfile

from .archive_io import digest, encode, save
from .motion_index import SCALE
from .normal_control_evidence import MEMORY_SNAPSHOT_LIMIT


CONTROL = {1: 'modern', 2: 'classic'}
CONDITION_COLUMNS = ('state', 'vertical', 'footwork_neutral_input', 'hitstop_active',
                     'hitstun_active', 'blockstun_active', 'hp_loss')
PAIR_COLUMNS = ('hurt_shape_id', 'strike_shape_id', 'samples', 'captures',
                'capture_kinds', 'opponent_ids', 'example_capture_id', 'example_idx',
                'example_source_frame')


def shape_summary(pairs, position, empty):
    known = sorted({row[position] for row in pairs if row[position] is not None})
    return {'shape_ids': known, 'unknown_samples': sum(row[2] for row in pairs if row[position] is None),
            'empty_samples': sum(row[2] for row in pairs if row[position] in empty),
            'multiple_observed_shapes': len(known) > 1}


def compare_shapes(a, b):
    if not a or not b:
        return 'unknown_on_both' if not a and not b else 'unknown_on_p1' if not a else 'unknown_on_p2'
    return 'same_observed_sets' if a == b else 'different_observed_sets'


def grouped_rows(db, build):
    # A single ordered key selects the lowest capture/idx and its source frame.
    return db.execute('''
        SELECT s.character,s.action,s.action_frame,s.state,
               CASE WHEN s.y=0 THEN 'ground' WHEN s.y>0 THEN 'above_ground'
                    WHEN s.y<0 THEN 'below_zero' ELSE 'unknown' END,
               CASE WHEN s.state='FOOTWORK' THEN s.input_relative=0 END,
               s.hitstop>0,s.hitstun>0,s.blockstun>0,s.loss>0,
               s.side,s.right_facing,s.hurt,s.strike,
               count(*),count(DISTINCT s.capture),group_concat(DISTINCT c.kind),
               group_concat(DISTINCT CASE WHEN s.side=1 THEN c.opponent ELSE 32 END),
               min(printf('%020d:%020d:%020d',s.capture,s.idx,s.source_frame))
        FROM samples s JOIN captures c ON c.id=s.capture
        WHERE c.build=?
        GROUP BY 1,2,3,4,5,6,7,8,9,10,11,12,13,14
        ORDER BY 1,2,3,4,5,6,7,8,9,10,11,12,13,14
        ''', (build,))


def frame_groups(db, build, shape_ids, empty):
    """Retain a joint rectangle pair for each observed variant and source."""
    for key, rows in groupby(grouped_rows(db, build), key=lambda row: row[:10]):
        character, action, frame, *condition = key
        players = []
        for (side, facing), variants in groupby(rows, key=lambda row: row[10:12]):
            if side not in CONTROL or facing not in (0, 1) or side == 1 and character != 32:
                raise ValueError('Motion index does not have the validated P1 modern / P2 classic pair.')
            pairs = []
            for row in variants:
                hurt, strike, samples, captures, kinds, opponents, example = row[12:]
                capture, idx, source_frame = map(int, example.split(':'))
                if any(shape is not None and shape not in shape_ids for shape in (hurt, strike)):
                    raise ValueError('Unknown motion index shape ID.')
                pairs.append([hurt, strike, samples, captures, sorted(kinds.split(',')),
                              sorted(map(int, opponents.split(','))), capture, idx, source_frame])
            players.append({'side': side, 'facing': 'right' if facing else 'left',
                            'control': CONTROL[side], 'shape_pairs': pairs,
                            'hurt': shape_summary(pairs, 0, empty),
                            'strike': shape_summary(pairs, 1, empty)})
        p1 = [p for p in players if p['side'] == 1]
        p2 = [p for p in players if p['side'] == 2]
        coverage = 'both_sides_observed' if p1 and p2 else 'missing_p1' if not p1 else 'missing_p2'
        comparisons = []
        for a in p1:
            for b in p2:
                joint = [{tuple(p[:2]) for p in group['shape_pairs'] if None not in p[:2]} for group in (a, b)]
                comparisons.append({'p1_facing': a['facing'], 'p2_facing': b['facing'],
                                    'hurt': compare_shapes(a['hurt']['shape_ids'], b['hurt']['shape_ids']),
                                    'strike': compare_shapes(a['strike']['shape_ids'], b['strike']['shape_ids']),
                                    'joint': compare_shapes(*joint)})
        observed = {(p['side'], p['facing']) for p in players}
        yield {'character_id': character, 'action_id': action, 'action_frame': frame,
               'condition': condition, 'coverage': coverage, 'players': players,
               'unobserved_side_facing': [[side, facing] for side in (1, 2) for facing in ('left', 'right')
                                          if (side, facing) not in observed],
               'comparisons': comparisons}


def action_inventory(frames, empty):
    inventory = defaultdict(lambda: defaultdict(set))
    for row in frames:
        key = row['character_id'], row['action_id']
        data = inventory[key]
        for player in row['players']:
            side = player['side']
            data[side].add(row['action_frame'])
            if side != 1:
                continue
            for kind in ('hurt', 'strike'):
                if player[kind]['shape_ids']:
                    data[kind].add(row['action_frame'])
                if any(shape not in empty for shape in player[kind]['shape_ids']):
                    data['nonempty_'+kind].add(row['action_frame'])
            data['sources'].update(p[6] for p in player['shape_pairs'])
            data['facings'].add(player['facing'])
            for p in player['shape_pairs']:
                data['capture_kinds'].update(p[4])
                data['opponents'].update(p[5])
    return inventory


def native_gaps(path, inventory, build):
    """Keep each native FAB definition separate; the live FAB form is unknown."""
    if not path.is_file():
        return {'status': 'hurt_audit_missing', 'items': [], 'audit_mismatches': []}
    gaps = defaultdict(list)
    mismatches = []
    payload = path.read_bytes()
    for row in csv.DictReader(io.StringIO(payload.decode('utf-8-sig'))):
        if row['版本'] != build:
            raise ValueError('Hurt audit build differs from motion index.')
        if row['角色编号'] == 'common':
            continue
        key = int(row['角色编号']), int(row['动作'])
        candidate = {'native_form_candidate': int(row['原生形态候选']),
                     'native_source_sha256': row['原生来源 SHA256'],
                     'audit_p2_action_frames': int(row['已读到的动作帧数']),
                     'native_hurt_spans': int(row['受击时间段'])}
        observed = inventory.get(key, {})
        p2_frames = len(observed.get(2, ()))
        if candidate['audit_p2_action_frames'] != p2_frames:
            mismatches.append({'character_id': key[0], 'action_id': key[1],
                               'current_p2_action_frames': p2_frames, **candidate})
        elif observed.get(1) and not p2_frames:
            gaps[key].append(candidate)
    result = []
    for (character, action), candidates in sorted(gaps.items()):
        observed = inventory[character, action]
        result.append({'character_id': character, 'action_id': action,
                       'native_definition_candidates': candidates,
                       'runtime_form': 'unresolved', 'side': 1, 'control': CONTROL[1],
                       'action_frame_count': len(observed[1]), 'known_hurt_action_frames': len(observed['hurt']),
                       'known_strike_action_frames': len(observed['strike']),
                       'nonempty_hurt_action_frames': len(observed['nonempty_hurt']),
                       'nonempty_strike_action_frames': len(observed['nonempty_strike']),
                       'facings': sorted(observed['facings']), 'capture_kinds': sorted(observed['capture_kinds']),
                       'opponent_ids': sorted(observed['opponents']),
                       'example_capture_ids': sorted(observed['sources'])})
    return {'status': 'available', 'hurt_audit_sha256': digest(payload), 'items': result,
            'audit_mismatches': mismatches}


def collect(root, db, meta):
    build = meta['build']
    captures = {cid: {'sha256': sha, 'file': file, 'kind': kind, 'p2_character_id': opponent}
                for cid, sha, file, kind, opponent in db.execute('''
                    SELECT id,sha,file,kind,opponent FROM captures WHERE build=?''', (build,))}
    shapes = dict(db.execute("SELECT id,rects='[]' FROM shapes"))
    empty = {sid for sid, is_empty in shapes.items() if is_empty}
    frames = list(frame_groups(db, build, shapes.keys(), empty))
    inventory = action_inventory(frames, empty)
    gaps = native_gaps(root/'derived'/'hurt-audit.csv', inventory, build)
    counts = Counter(row['coverage'] for row in frames)
    characters = defaultdict(Counter)
    for row in frames:
        counter = characters[row['character_id']]
        counter[row['coverage']] += 1
        counter['frame_condition_groups'] += 1
        if row['condition'] == ['FOOTWORK', 'ground', 1, 0, 0, 0, 0]:
            counter['neutral_ground_footwork_groups'] += 1
    for (character, _), observed in inventory.items():
        counter = characters[character]
        counter['observed_p1_actions'] += bool(observed[1])
        counter['observed_p2_actions'] += bool(observed[2])
        counter['both_sides_observed_actions'] += bool(observed[1] and observed[2])
    comparisons = Counter((kind, pair[kind]) for row in frames for pair in row['comparisons']
                          for kind in ('hurt', 'strike', 'joint'))
    examples = {p[6] for row in frames for player in row['players'] for p in player['shape_pairs']}
    samples = sum(p[2] for row in frames for player in row['players'] for p in player['shape_pairs'])
    return {'schema': 1, 'build': build,
            'motion_index': {'file': meta['file'], 'version': meta['version'], 'scale': SCALE,
                             'snapshot_captures': len(captures), 'snapshot_samples': samples,
                             'metadata_counts_match': meta.get('captures') == len(captures)
                             and meta.get('observations') == samples},
            'scope': ['Local indexed native captures only. Live FAB form is not identified by this index.',
                      'Current motion_index.samples validates P1 Ingrid Modern / P2 Classic throughout each capture.',
                      'Shapes refer to motion-index shapes.id, actor-relative, facing normalized; null is unknown, [] is observed empty.',
                      'Conditions are recorded state, height, neutral input during footwork and active contact flags; null is unknown or inapplicable.',
                      'Shape comparisons describe observed sets in recorded conditions only; no slot equivalence, opposite-facing equivalence or hit prediction.',
                      'P1-only evidence is usable for its recorded slot, mode, action, frame and condition; native form candidates remain unresolved.'],
            'condition_columns': CONDITION_COLUMNS, 'shape_pair_columns': PAIR_COLUMNS,
            'empty_shape_ids': sorted(empty), 'sources': {cid: captures[cid] for cid in sorted(examples)},
            'summary': {'frame_condition_groups': len(frames), 'coverage': dict(counts),
                        'neutral_ground_footwork_groups': sum(row['condition'] == ['FOOTWORK', 'ground', 1, 0, 0, 0, 0]
                                                               for row in frames),
                        'shape_comparisons': {kind: {status: n for (k, status), n in comparisons.items() if k == kind}
                                              for kind in ('hurt', 'strike', 'joint')},
                        'p1_only_actions': sum(bool(data[1]) and not data[2] for data in inventory.values()),
                        'p1_only_native_gap_actions': len(gaps['items']),
                        'p1_only_native_gap_definitions': sum(len(row['native_definition_candidates']) for row in gaps['items']),
                        'hurt_audit_mismatches': len(gaps['audit_mismatches']),
                        'characters': {str(cid): dict(counters) for cid, counters in sorted(characters.items())}},
            'frames': frames, 'p1_native_gaps': gaps}


def run(root):
    root = Path(root).resolve()
    meta = json.loads((root/'derived'/'motion-index.json').read_bytes())
    if meta['scale'] != SCALE:
        raise ValueError('Unexpected motion index rectangle scale.')
    with ExitStack() as stack:
        source = stack.enter_context(closing(sqlite3.connect((root/meta['file']).as_uri()+'?mode=ro', uri=True)))
        source.execute('BEGIN')
        pages, = source.execute('PRAGMA page_count').fetchone()
        page_size, = source.execute('PRAGMA page_size').fetchone()
        path = ':memory:'
        if pages * page_size > MEMORY_SNAPSHOT_LIMIT:
            directory = stack.enter_context(tempfile.TemporaryDirectory(dir=root, prefix='.side-motion-'))
            path = Path(directory)/'motion.sqlite3'
        db = stack.enter_context(closing(sqlite3.connect(path)))
        source.backup(db)
        source.close()
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        return collect(root, db, meta)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--save', action='store_true', help='Replace derived/side-motion-audit.json')
    args = parser.parse_args()
    result = run(args.root)
    if args.save:
        save(args.root/'derived'/'side-motion-audit.json', encode(result).encode())
        print(encode(result['summary']))
    else:
        print(encode(result))


if __name__ == '__main__':
    main()
