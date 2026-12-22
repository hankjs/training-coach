"""Read-only inventory of collected, executable and unresolved native probes."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing, ExitStack
import csv
import io
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from . import ingrid_extensions, roster_commands, special_trials
from .archive_io import digest, encode, save
from .normal_control_evidence import MEMORY_SNAPSHOT_LIMIT
from .special_audit import verdict


WAITS = (16, 33)
CAPTURE = re.compile(r'special-\d+-\d+\.json\Z')
SHA = re.compile(r'[0-9a-f]{64}\Z')
HEADER_LIMIT = 65536
STATES = ('offline_existing', 'training_pending', 'review_conditions', 'complete')


def read_json(path):
    return json.loads(path.read_bytes())


def planned_recipes(roster):
    """Native plan identity includes the recorded actor and the control mode."""
    purchased = set(roster_commands.purchased_characters(roster))
    result = {}

    def add(recipes, character, candidates):
        for name, plan in recipes.items():
            result[name] = {'character_id': character, 'character': roster['characters'][str(character)]['name'],
                            'control': 'modern' if plan['slot'] == 1 else 'classic',
                            'plan': plan, 'candidate_action_ids': list(candidates(name))}

    if 32 in purchased:
        legacy = special_trials.recipes()
        for cid, slot in ((32, 1), (10, 2)):
            if 10 not in purchased:
                continue
            add({name: plan for name, plan in legacy.items() if plan['slot'] == slot},
                cid, lambda name: (legacy[name]['target'],))
        if 10 in purchased:
            add(ingrid_extensions.recipes(), 32, ingrid_extensions.candidates)
        for cid in sorted(purchased):
            add(special_trials.pending_roster(cid), cid, lambda name: roster_commands.candidates(cid, name))
    return result


def capture_paths(root, spools):
    """Deduplicate names across hard-linked raw/spool copies without hashing frames."""
    found = defaultdict(list)
    for folder in (root/'raw', root/'spool', *spools):
        if not folder.is_dir():
            continue
        folder = folder.resolve()
        for path in sorted(folder.glob('special-*.json')):
            if CAPTURE.fullmatch(path.name) and path.is_file() and not path.is_symlink():
                if path not in found[path.name]:
                    found[path.name].append(path)
    return found


def same_capture(copies):
    identities = set()
    for path in copies:
        stat = path.stat()
        identities.add((stat.st_dev, stat.st_ino))
    return len(identities) == 1


def json_part(text, name):
    match = re.search(r'"' + name + r'"\s*:\s*(?=\{)', text)
    if not match:
        raise ValueError('missing ' + name)
    return json.JSONDecoder().raw_decode(text, match.end())[0]


def capture_header(path):
    """Read only first frame and completed-trial metadata, never certify the payload."""
    with path.open('rb') as f:
        head = f.read(HEADER_LIMIT).decode('utf-8', errors='ignore')
        f.seek(max(0, path.stat().st_size - HEADER_LIMIT))
        tail = f.read(HEADER_LIMIT).decode('utf-8', errors='ignore')
    start = re.search(r'"frames"\s*:\s*\[\s*', head)
    if not start:
        raise ValueError('missing initial frame')
    frame = json.JSONDecoder().raw_decode(head, start.end())[0]
    trial = json_part(tail, 'trial')
    summary = json_part(tail, 'summary')
    return frame, trial, summary


def validate_header(frame, trial, summary, recipe, build):
    plan = recipe['plan']
    wait = trial['wait']
    if wait not in WAITS or any(trial.get(k) != v for k, v in plan.items()):
        raise ValueError('plan or wait differs')
    if trial.get('target') != plan.get('target'):
        raise ValueError('target differs')
    steps = [[0, wait], *plan['command'], [0, plan['tail']]]
    total = sum(n for _, n in steps)
    if ([[row['relative_mask'], row['frames']] for row in trial['steps']] != steps
            or trial['total'] != total or summary.get('total') != total or summary.get('status') != 'completed'):
        raise ValueError('incomplete or changed capture plan')
    a, b = frame['players']
    expected_opponent = 10 if plan['slot'] == 1 else recipe['character_id']
    context = frame['context']
    if (frame['build_label'] != build or not frame['paused'] or context['mode'] != 2
            or context['training_verified'] is not True or context['network_checked'] is not True
            or context['network_battle'] is not False or frame['recording_playing'] is not False
            or (a['character'], a['style'], b['character'], b['style']) != (32, 'modern', expected_opponent, 'classic')
            or (a['x'], b['x']) != (-1.5, 1.5)):
        raise ValueError('wrong build, pairing, or training setup')


def audit_row(row, recipe):
    wait = int(row['等待'])
    plan = recipe['plan']
    target = int(row['首选候选']) if row['首选候选'] else None
    if wait not in WAITS or int(row['操作侧']) != plan['slot'] or target != plan.get('target'):
        raise ValueError('audit plan or wait differs')
    if not SHA.fullmatch(row['SHA256']) or not CAPTURE.fullmatch(row['原始文件']):
        raise ValueError('invalid audit source identity')
    plan_steps = [[0, wait], *plan['command'], [0, plan['tail']]]
    masks = [0] + [mask for mask, frames in plan_steps for _ in range(frames)] + [0]*3
    first_press = next(i for i, mask in enumerate(masks) if mask >= 16)
    final_press = max(i for i in range(1, len(masks)) if masks[i] & ~masks[i-1] & ~15)
    if int(row['首次按键']) != first_press:
        raise ValueError('audit first press differs from plan')
    found = bool(row['候选首次出现帧'])
    actions = tuple(a for a in json.loads(row['动作序列']) if a >= 600)
    if found:
        observed = int(row['候选首次出现帧'])
        if not final_press <= observed < len(masks):
            raise ValueError('audit observed candidate outside action window')
        if (target is None or not row['该帧实测动作']
                or int(row['该帧实测动作']) not in recipe['candidate_action_ids']
                or int(row['该帧实测动作']) not in actions):
            raise ValueError('audit claimed unmatched candidate')
    elif row['该帧实测动作']:
        raise ValueError('missing observed candidate frame')
    events = tuple((idx-wait, side, kind) for idx, side, kind in json.loads(row['接触记录']))
    relative = lambda value: int(value)-wait if value else None
    signature = (actions, events, int(row['对方累计掉血']),
                 (int(row['己方斗气最大净减少']), int(row['己方超必杀槽最大净减少'])),
                 relative(row['物件首次出现']), relative(row['候选首次出现帧']))
    return {'wait': wait, 'matched': found, 'signature': signature, 'sha256': row['SHA256'],
            'file': row['原始文件'], 'observed_action_ids': list(actions)}


def read_special_audit(root, plans, paths, build):
    groups = defaultdict(list)
    issues = defaultdict(list)
    names = set()
    owners = {}
    file_owners = {}
    audit = root/'derived'/'special-audit.csv'
    meta = root/'derived'/'special-audit.json'
    raw_folder = (root/'raw').resolve()
    if audit.is_file() and meta.is_file() and read_json(meta)['build'] != build:
        raise ValueError('special audit build mismatch')
    if not audit.is_file():
        return groups, issues, names
    with audit.open(encoding='utf-8-sig') as stream:
        for row in csv.DictReader(stream):
            name, file = row['试验'], row['原始文件']
            try:
                entry = audit_row(row, plans[name])
                if file not in paths:
                    raise ValueError('audited original file missing')
                if not same_capture(paths[file]):
                    raise ValueError('conflicting same-name audit capture identities')
                if all(path.parent != raw_folder for path in paths[file]):
                    raise ValueError('audited original awaiting archive copy')
                key = entry['sha256']
                owner = (name, entry['wait'], file)
                if file in file_owners and file_owners[file] != (name, entry['wait'], key):
                    issues[file_owners[file][0]].append({'file': file, 'error': 'conflicting audit file identity'})
                    raise ValueError('conflicting audit file identity')
                if key in owners and owners[key] != owner:
                    issues[owners[key][0]].append({'file': owners[key][2], 'error': 'duplicate audit source SHA'})
                    raise ValueError('duplicate audit source SHA')
                if key not in owners:
                    groups[name].append(entry)
                owners[key] = owner
                file_owners[file] = (name, entry['wait'], key)
                names.add(file)
            except (OSError, KeyError, ValueError, TypeError) as exc:
                issues[name].append({'file': file, 'error': str(exc)})
    return groups, issues, names


def unaudited_captures(paths, audited, plans, build):
    groups = defaultdict(list)
    issues = defaultdict(list)
    unassigned = []
    for file, copies in paths.items():
        if file in audited:
            continue
        name = None
        try:
            if not same_capture(copies):
                entry = {'file': file, 'paths': [str(p) for p in copies], 'error': 'conflicting same-name capture identities'}
                affected = set()
                for copy in copies:
                    try:
                        _, trial, _ = capture_header(copy)
                        if trial['name'] in plans:
                            affected.add(trial['name'])
                    except (OSError, KeyError, ValueError, TypeError, IndexError):
                        continue
                if affected:
                    for recipe in affected:
                        issues[recipe].append(entry)
                else:
                    unassigned.append(entry)
                continue
            frame, trial, summary = capture_header(copies[0])
            name = trial['name']
            validate_header(frame, trial, summary, plans[name], build)
            groups[name].append({'wait': trial['wait'], 'file': file, 'paths': [str(p) for p in copies],
                                 'source_validation': 'bounded_metadata_only_payload_and_sha_pending'})
        except (OSError, KeyError, ValueError, TypeError, IndexError) as exc:
            entry = {'file': file, 'paths': [str(p) for p in copies], 'error': str(exc)}
            if name in plans:
                issues[name].append(entry)
            else:
                unassigned.append(entry)
    return groups, issues, unassigned


def route_recipes(plans, audited, existing, issues):
    result = []
    for name, recipe in sorted(plans.items(), key=lambda pair: (pair[1]['character_id'], pair[0])):
        rows = audited[name]
        files = existing[name]
        pair_verdict = verdict([(r['wait'], r['matched'], r['signature']) for r in rows])
        anomalous = bool(issues[name]) or bool(rows) and (not all(r['matched'] for r in rows)
                     or len({r['signature'] for r in rows}) != 1)
        waits = []
        for wait in WAITS:
            native_rows = [r for r in rows if r['wait'] == wait]
            pending_files = [r for r in files if r['wait'] == wait]
            if pending_files:
                state, reason = 'offline_existing', 'existing_capture_needs_payload_validation_and_indexing'
            elif anomalous:
                state, reason = 'review_conditions', 'audit_missing_target_or_divergent_signature_or_source_issue'
            elif native_rows:
                state, reason = 'complete', 'audited_target_seen_at_this_wait'
            else:
                state, reason = 'training_pending', 'no_known_capture_for_verified_recipe_wait'
            waits.append({'wait': wait, 'state': state, 'reason': reason,
                          'audited': [{k: v for k, v in r.items() if k != 'signature'} for r in native_rows],
                          'unindexed': pending_files})
        states = {r['state'] for r in waits}
        state = next(s for s in STATES if s in states)
        if 'review_conditions' in states and 'offline_existing' not in states:
            state = 'review_conditions'
        result.append({**recipe, 'recipe': name, 'state': state, 'audit_pair_verdict': pair_verdict,
                       'reference_probe': recipe['plan'].get('target') is None, 'waits': waits,
                       'issues': issues[name]})
    return result


def readonly(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)


def motion_action_observations(path, build, check_p1):
    """Use the existing action index once, including the exact player slot."""
    with ExitStack() as stack:
        source = stack.enter_context(closing(readonly(path)))
        source.execute('BEGIN')
        pages, = source.execute('PRAGMA page_count').fetchone()
        page_size, = source.execute('PRAGMA page_size').fetchone()
        snapshot = ':memory:'
        if pages * page_size > MEMORY_SNAPSHOT_LIMIT:
            directory = stack.enter_context(tempfile.TemporaryDirectory(dir=path.parent, prefix='.collection-queue-'))
            snapshot = Path(directory)/'motion.sqlite3'
        db = stack.enter_context(closing(sqlite3.connect(snapshot)))
        source.backup(db)
        source.close()
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        fields = {row[1] for row in db.execute('PRAGMA table_info(samples)')}
        frame_count = 'count(DISTINCT action_frame)' if 'action_frame' in fields else 'NULL'
        observed = defaultdict(dict)
        for character, side, action, samples, frames in db.execute(f'''
                SELECT character,side,action,count(*),{frame_count} FROM samples GROUP BY 1,2,3'''):
            if side not in (1, 2):
                raise ValueError('Unexpected motion index actor slot.')
            observed[character, action][side] = {'samples': samples, 'action_frames': frames}
        captures = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='captures'").fetchone():
            if db.execute('SELECT 1 FROM captures WHERE build<>? LIMIT 1', (build,)).fetchone():
                raise ValueError('Motion index capture build mismatch.')
            captures = {str(cid): {'sha256': sha, 'file': file, 'kind': kind, 'p2_character_id': opponent}
                        for cid, sha, file, kind, opponent in db.execute('SELECT id,sha,file,kind,opponent FROM captures')}
        only_p1 = [action for (cid, action), sides in observed.items() if cid == 32 and set(sides) == {1}]
        p1_evidence = {}
        if check_p1 and only_p1 and captures and {'action_frame', 'hurt', 'strike', 'right_facing', 'capture'} <= fields:
            placeholders = ','.join('?' for _ in only_p1)
            for action, hurt, strike, nonempty_hurt, nonempty_strike, source_ids, facings in db.execute(f'''
                    SELECT action,
                           count(DISTINCT CASE WHEN hurt IN (SELECT id FROM shapes) THEN action_frame END),
                           count(DISTINCT CASE WHEN strike IN (SELECT id FROM shapes) THEN action_frame END),
                           count(DISTINCT CASE WHEN hurt IN (SELECT id FROM shapes WHERE rects<>'[]') THEN action_frame END),
                           count(DISTINCT CASE WHEN strike IN (SELECT id FROM shapes WHERE rects<>'[]') THEN action_frame END),
                           group_concat(DISTINCT capture),group_concat(DISTINCT right_facing)
                    FROM samples WHERE character=32 AND side=1 AND action IN ({placeholders}) GROUP BY action
                    ''', only_p1):
                ids = set(source_ids.split(','))
                p1_evidence[action] = {'known_hurt_action_frames': hurt, 'known_strike_action_frames': strike,
                                       'nonempty_hurt_action_frames': nonempty_hurt, 'nonempty_strike_action_frames': nonempty_strike,
                                       'facings': sorted({'0': 'left', '1': 'right'}[f] for f in facings.split(',')),
                                       'capture_kinds': sorted({captures[c]['kind'] for c in ids}),
                                       'opponent_ids': sorted({captures[c]['p2_character_id'] for c in ids}),
                                       'capture_ids': ids}
    return observed, captures, p1_evidence


def side_audit_evidence(root, meta, hurt_sha, definitions, observed, captures, p1_evidence):
    """A saved side audit must describe this index and these raw capture identities."""
    path = root/'derived'/'side-motion-audit.json'
    result = {'file': path.name, 'status': 'missing', 'usable_for_p1_reuse': False}
    if not path.is_file():
        return result, {}
    try:
        payload = path.read_bytes()
        doc = json.loads(payload)
        result['sha256'] = digest(payload)
        index = doc['motion_index']
        gaps = doc['p1_native_gaps']
        samples = sum(r['samples'] for sides in observed.values() for r in sides.values())
        inputs = [root/'derived'/'motion-index.json', root/'derived'/'hurt-audit.csv', root/meta['file'],
                  Path(str(root/meta['file'])+'-wal')]
        audit_mtime = path.stat().st_mtime_ns
        newer = [p.name for p in inputs if p.is_file() and p.stat().st_size > 0 and p.stat().st_mtime_ns > audit_mtime]
        if (doc['schema'] != 1 or doc['build'] != meta['build']
                or any(index[k] != meta.get(k) for k in ('file', 'version', 'scale'))
                or not index['metadata_counts_match'] or index['snapshot_captures'] != len(captures)
                or index['snapshot_samples'] != samples or meta.get('captures') != len(captures)
                or meta.get('observations') != samples or gaps['status'] != 'available'
                or gaps['hurt_audit_sha256'] != hurt_sha or newer):
            return {**result, 'status': 'stale', 'reason': 'snapshot_or_hurt_audit_changed', 'newer_inputs': newer}, {}
        if any(captures.get(cid) != value for cid, value in doc['sources'].items()):
            return {**result, 'status': 'stale', 'reason': 'source_capture_identity_changed'}, {}
        reuse = {}
        for item in gaps['items']:
            cid, action = item['character_id'], item['action_id']
            sources = item['example_capture_ids']
            sides = observed.get((cid, action), {})
            checked = p1_evidence.get(action, {})
            if (cid != 32 or item['side'] != 1 or item['control'] != 'modern'
                    or item['runtime_form'] != 'unresolved' or 1 not in sides or 2 in sides
                    or item['action_frame_count'] != sides[1]['action_frames']
                    or not checked or not sources or any(str(source) not in doc['sources'] for source in sources)
                    or not {str(source) for source in sources} <= checked['capture_ids']):
                raise ValueError('Invalid P1-only evidence scope or source index.')
            if any(value != item[key] for key, value in checked.items() if key != 'capture_ids'):
                raise ValueError('P1-only shape frame counts or observed conditions differ from current observations.')
            for candidate in item['native_definition_candidates']:
                key = cid, action, candidate['native_form_candidate'], candidate['native_source_sha256']
                if key in reuse or candidate['audit_p2_action_frames'] != 0 or definitions.get(key) != 0:
                    raise ValueError('Invalid or duplicated native definition candidate.')
                reuse[key] = item
        expected = {key for key, p2_frames in definitions.items() if p2_frames == 0
                    and set(observed.get(key[:2], {})) == {1}}
        if reuse.keys() != expected:
            raise ValueError('P1-only definition candidates differ from current side observations.')
        return {**result, 'status': 'current', 'usable_for_p1_reuse': True}, reuse
    except (OSError, KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
        return {**result, 'status': 'invalid', 'reason': str(exc)}, {}


def archived_probe_candidates(recipes):
    """Pending captures may contain a missing ID; check them offline before remeasuring."""
    result = defaultdict(set)
    for recipe in recipes:
        cid, side = recipe['character_id'], recipe['plan']['slot']
        candidates = set()
        for wait in recipe['waits']:
            if wait['unindexed'] or wait['state'] == 'review_conditions':
                candidates.update(recipe['candidate_action_ids'])
            for audited in wait['audited']:
                candidates.update(audited['observed_action_ids'])
        for action in candidates:
            result[cid, action, side].add(recipe['recipe'])
    return result


def native_gaps(root, roster, recipes=()):
    path = root/'derived'/'hurt-audit.csv'
    meta_path = root/'derived'/'motion-index.json'
    if not path.is_file() or not meta_path.is_file():
        return {'status': 'source_missing'}
    meta_payload = meta_path.read_bytes()
    meta = json.loads(meta_payload)
    if meta['build'] != roster['build']:
        raise ValueError('motion index build mismatch')
    if not (root/meta['file']).is_file():
        return {'status': 'source_missing'}
    observed, captures, p1_evidence = motion_action_observations(root/meta['file'], meta['build'],
                                                                (root/'derived'/'side-motion-audit.json').is_file())
    payload = path.read_bytes()
    rows = list(csv.DictReader(io.StringIO(payload.decode('utf-8-sig'))))
    if any(row['版本'] != roster['build'] for row in rows):
        raise ValueError('hurt audit build mismatch')
    definitions = {(int(row['角色编号']), int(row['动作']), int(row['原生形态候选']), row['原生来源 SHA256']):
                   int(row['已读到的动作帧数']) for row in rows if row['角色编号'] != 'common'}
    hurt_sha = digest(payload)
    side_audit, reuse = side_audit_evidence(root, meta, hurt_sha, definitions, observed, captures, p1_evidence)
    probe_candidates = archived_probe_candidates(recipes)
    groups = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    side_groups = defaultdict(lambda: {'actions_by_command_category': defaultdict(list), 'probe_recipes_by_action': {}})
    reuse_p1 = []
    rectangle_anomalies = []
    side_counts = defaultdict(Counter)
    purchased = set(roster_commands.purchased_characters(roster))
    catalog = {c: roster_commands.inventory(c) for c in purchased}
    for row in rows:
        if row['角色编号'] == 'common':
            counts['common_definitions_unassigned'] += 1
            continue
        cid, action = int(row['角色编号']), int(row['动作'])
        if cid not in purchased:
            continue
        style, sha = int(row['原生形态候选']), row['原生来源 SHA256']
        audit_p2_frames = int(row['已读到的动作帧数'])
        sides = observed.get((cid, action), {})
        category = catalog[cid].get(action, 'unknown')
        evidence = row.get('证据')
        differing_samples = int(row.get('框形差异样本') or 0)
        variable_frames = int(row.get('同帧不同框形的帧数') or 0)
        rectangle_anomaly = evidence in ('有差异', '同帧多形状') or differing_samples > 0 or variable_frames > 0
        if rectangle_anomaly:
            rectangle_anomalies.append({'character_id': cid, 'action_id': action, 'native_style': style,
                                        'native_source_sha256': sha, 'side': 2, 'runtime_form': 'unresolved',
                                        'audit_evidence': evidence, 'audit_p2_action_frames': audit_p2_frames,
                                        'audit_differing_samples': differing_samples, 'audit_variable_frames': variable_frames,
                                        'current_p2_action_frames': sides.get(2, {}).get('action_frames', 0),
                                        'next_action': 'offline_review_native_candidate_and_observed_rectangles'})
        if not audit_p2_frames:
            state = ('p2_observed_in_motion_index' if 2 in sides else 'other_side_observed' if sides
                     else 'no_native_observed_action_id')
            key = (cid, style, sha, state)
            groups[key][category].append(action)
            counts[state] += 1
        for side in (1, 2):
            source = reuse.get((cid, action, style, sha)) if side == 1 and not audit_p2_frames else None
            possible_probes = probe_candidates.get((cid, action, side), set())
            p2_observed_frames = sides.get(2, {}).get('action_frames')
            audit_conflict = side == 2 and (bool(audit_p2_frames) != (2 in sides)
                             or p2_observed_frames is not None and audit_p2_frames != p2_observed_frames)
            if source:
                state = 'offline_reuse_p1'
                reuse_p1.append({'character_id': cid, 'character': roster['characters'][str(cid)]['name'],
                                 'action_id': action, 'native_style': style, 'native_source_sha256': sha,
                                 'side': 1, 'control': 'modern', 'command_category': category,
                                 'runtime_form': 'unresolved', 'side_audit_sha256': side_audit['sha256'],
                                 'observed_scope': {k: v for k, v in source.items() if k not in
                                                    ('character_id', 'action_id', 'native_definition_candidates', 'runtime_form', 'side', 'control')},
                                 'next_action': 'offline_review_recorded_p1_frames_and_resolve_native_form'})
            else:
                if audit_conflict:
                    state = 'review_hurt_audit_mismatch'
                elif side == 2 and rectangle_anomaly:
                    state = 'review_rectangle_difference'
                elif side in sides:
                    state = ('refresh_side_audit' if side == 1 and not audit_p2_frames
                             and side_audit['status'] != 'current' else 'review_observed_action_and_form')
                elif possible_probes:
                    state = 'review_archived_probe_candidates'
                else:
                    state = 'training_observation_gap'
                key = (cid, style, sha, side, state)
                side_groups[key]['actions_by_command_category'][category].append(action)
                if possible_probes:
                    side_groups[key]['probe_recipes_by_action'][str(action)] = sorted(possible_probes)
            side_counts[side][state] += 1

    grouped_tasks = {'offline_review': [], 'training_gaps': []}
    actions = {'review_hurt_audit_mismatch': 'offline_reconcile_hurt_audit_and_motion_index',
               'review_rectangle_difference': 'offline_review_native_candidate_and_observed_rectangles',
               'review_observed_action_and_form': 'offline_review_recorded_action_frames_and_native_form',
               'refresh_side_audit': 'offline_rebuild_side_audit_from_current_motion_index',
               'review_archived_probe_candidates': 'offline_check_existing_probe_payloads_and_index',
               'training_observation_gap': 'training_observe_missing_slot_after_character_control_and_form_resolution'}
    for (cid, style, sha, side, state), task in sorted(side_groups.items()):
        bucket = 'training_gaps' if state == 'training_observation_gap' else 'offline_review'
        grouped_tasks[bucket].append({'character_id': cid, 'character': roster['characters'][str(cid)]['name'],
                                      'native_style': style, 'native_source_sha256': sha, 'side': side,
                                      'state': state, 'runtime_form': 'unresolved', 'execution_ready': False,
                                      'control_requirement': 'unresolved',
                                      'next_action': actions[state], **task})
    index_identity = {key: meta.get(key) for key in ('file', 'version', 'scale', 'captures', 'observations')}
    index_identity.update(metadata_sha256=digest(meta_payload), snapshot_captures=len(captures),
                          snapshot_observations=sum(r['samples'] for sides in observed.values() for r in sides.values()))
    return {'status': 'available', 'motion_index': index_identity, 'hurt_audit_sha256': hurt_sha,
            'counts': dict(counts), 'groups': [
        {'character_id': cid, 'character': roster['characters'][str(cid)]['name'], 'native_style': style,
         'native_source_sha256': sha, 'state': state, 'actions_by_command_category': dict(categories),
         'next_action': 'offline_resolve_context_and_existing_observations'}
        for (cid, style, sha, state), categories in sorted(groups.items())],
        'side_audit': side_audit, 'side_tasks': {'counts_by_side': {str(side): dict(states) for side, states in sorted(side_counts.items())},
                                              'offline_reuse_p1': reuse_p1, **grouped_tasks,
                                              'rectangle_anomalies': rectangle_anomalies},
        'scope': 'P2 hurt audit and independently indexed side/action presence. Queue counts are native definition × slot. '
                 'Native FAB form, input/control availability and full frames remain unresolved. P1 evidence never fills P2. '
                 'Training gaps have no action ID on the requested slot or known pending probe candidate; context and executable input must still be resolved.'}


def ranked_gaps(root, roster):
    path = root/'ranked'/'controls.sqlite3'
    if not path.is_file():
        return {'status': 'source_missing'}
    purchased = {entry['name'] for cid, entry in roster['characters'].items() if cid != 'common'}
    db = readonly(path)
    try:
        db.row_factory = sqlite3.Row
        rows = db.execute('''SELECT character,source_mode,source_action_id,source_action_ids_json,source_label,
            source_classic_normalized,mechanic,label_confidence,reason,classification,qualified,count(*) AS events
            FROM ranked_control_events WHERE classification IN ('pending','classic_only_candidate','modern_only_candidate')
            GROUP BY 1,2,3,4,5,6,7,8,9,10,11 ORDER BY character,events DESC,source_action_id''')
        result = []
        cohorts = Counter()
        for row in rows:
            if row['character'] not in purchased:
                continue
            body = dict(row)
            body['source_action_ids'] = json.loads(body.pop('source_action_ids_json'))
            body['next_action'] = 'offline_check_reference_and_archived_native_evidence'
            result.append(body)
            cohorts['qualified' if body['qualified'] == 1 else 'background' if body['qualified'] == 0 else 'unknown_side'] += body['events']
        return {'status': 'available', 'groups': result, 'events': sum(r['events'] for r in result),
                'events_by_cohort': dict(cohorts),
                'scope': 'shared source replay observations; input candidates, no native geometry or execution verification'}
    finally:
        db.close()


def inventory(root, spools=()):
    root = Path(root).resolve()
    roster = read_json(root/'derived'/'roster.json')
    plans = planned_recipes(roster)
    paths = capture_paths(root, tuple(Path(path) for path in spools))
    audited, issues, known_names = read_special_audit(root, plans, paths, roster['build'])
    existing, more_issues, unassigned = unaudited_captures(paths, known_names, plans, roster['build'])
    for name, rows in more_issues.items():
        issues[name].extend(rows)
    recipes = route_recipes(plans, audited, existing, issues)
    character_waits = defaultdict(Counter)
    for recipe in recipes:
        character_waits[recipe['character']].update(wait['state'] for wait in recipe['waits'])
    return {'schema': 'footwork-coach.collection-queue.v1', 'build': roster['build'], 'readonly': True,
            'recipe_counts': dict(Counter(r['state'] for r in recipes)),
            'wait_counts': dict(Counter(w['state'] for r in recipes for w in r['waits'])),
            'character_wait_counts': {character: dict(counts) for character, counts in character_waits.items()},
            'special_probes': recipes, 'unassigned_raw_captures': unassigned,
            'unassigned_audit_rows': {name: entries for name, entries in issues.items() if name not in plans},
            'native_action_gaps': native_gaps(root, roster, recipes), 'ranked_control_gaps': ranked_gaps(root, roster),
            'modern_preconditions': ingrid_extensions.pending() if '32' in roster['characters'] else {},
            'scope': 'Capture/condition planning only. Completion means audited probe coverage, not complete motion, matchup or damage equivalence. Existing indexed hashes are referenced without rehashing large source payloads.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--spool', type=Path, action='append', default=[], help='Additional local capture folder (repeatable)')
    parser.add_argument('--save', action='store_true', help='Atomically rebuild derived/collection-queue.json')
    args = parser.parse_args()
    report = inventory(args.archive, args.spool)
    if args.save:
        destination = args.archive.resolve()/'derived'/'collection-queue.json'
        save(destination, encode(report).encode())
        native = report['native_action_gaps']
        side_tasks = native.get('side_tasks', {})
        report = {'file': str(destination), 'build': report['build'], 'recipe_counts': report['recipe_counts'],
                  'wait_counts': report['wait_counts'], 'native_action_counts': report['native_action_gaps'].get('counts'),
                  'native_side_counts': side_tasks.get('counts_by_side'), 'side_audit_status': native.get('side_audit', {}).get('status'),
                  'rectangle_anomalies': len(side_tasks.get('rectangle_anomalies', ())),
                  'ranked_control_events': report['ranked_control_gaps'].get('events_by_cohort'),
                  'unassigned_raw_captures': len(report['unassigned_raw_captures']),
                  'unassigned_audit_recipes': len(report['unassigned_audit_rows'])}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
