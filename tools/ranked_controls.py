"""Rebuild a compact, offline control-candidate index from shared ranked tracks.

The source clock and control style always remain source observations. A mapped
input is a research candidate; no native action identity, damage, frame timing,
input sequence or equivalent outcome is certified by this index.
"""

import argparse
from collections import Counter, OrderedDict, defaultdict
import csv
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import zlib

from .archive_io import digest, encode
from .import_sfstats import SCHEMA as OBSERVATION_SCHEMA
from .ranked_inventory import integer
from .ranked_store import SFSTATS_CHARACTERS, normalized_name, selected_character
from .roster_commands import CATALOG, _classify as classify_native_command


BUTTON_ORDER = ('LP', 'MP', 'HP', 'LK', 'MK', 'HK')
# Bound retained key bytes to 8 MiB even when a source has large labels or ID groups.
EVENT_CACHE_LIMIT = 16_384
EVENT_KEY_BYTES = 512
CLASSIC_BUTTON = r'LP|MP|HP|LK|MK|HK|P{1,3}|K{1,3}|THROW|DI|DP|DRC'
CLASSIC = re.compile(rf'(?P<prefix>>?(?:J\.)?)(?:(?P<motion>\[\d\]\d+|\d+)\+?)?'
                     rf'(?P<buttons>(?:{CLASSIC_BUTTON})(?:\+(?:{CLASSIC_BUTTON}))*)\Z')
DIRECTION_ONLY = re.compile(r'>?(?:J\.)?\d+')
STATE_MECHANICS = {'block', 'hitstun', 'knockdown', 'throw_tech', 'jump', 'dash', 'backdash',
                   'drive_parry', 'drive_rush', 'drive_impact', 'drive_reversal'}
MODERN_BUTTONS = ('AUTO', 'SP', 'L', 'M', 'H', 'ANY')
MOVE_REFERENCE = CATALOG.with_name('move_reference.json')
FAT_DIRECTIONS = {'db': '1', 'd': '2', 'df': '3', 'b': '4', 'f': '6'}
FAT_MOTIONS = {'qcf': '236', 'qcb': '214', 'f,d,df': '623', 'b,d,db': '421',
               'hcb': '63214', 'hcf': '41236', 'd,d': '22'}
FAT_PRECONDITION = re.compile(r'\b(?:cannot be used|can only be used|only (?:available|usable|accessible)|'
                              r'unavailable|must (?:have|be in)|only works (?:while|when|during|after))\b', re.I)


def normalize_classic(value):
    """Canonicalize observed notation, retaining strength, motion and context."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = re.sub(r'\s+', '', value.upper())
    if text == 'RAWDR':
        return 'RAW DR'
    if text in ('NORMAL', 'N'):
        return text
    if DIRECTION_ONLY.fullmatch(text):
        return text.replace('J.', 'j.')
    match = CLASSIC.fullmatch(text)
    if not match:
        return None
    prefix, motion, keys = match.groups()
    # Exactly three strengths exist per family. A double or single
    # unspecified strength, by contrast, cannot identify a unique chord.
    keys = ([k for k in BUTTON_ORDER if k.endswith(keys[0])]
            if keys in ('PPP', 'KKK') else keys.split('+'))
    if len(keys) > 1:
        if len(set(keys)) != len(keys) or not all(k in BUTTON_ORDER for k in keys):
            return None
        keys = [button for button in BUTTON_ORDER if button in keys]
    return prefix.replace('J.', 'j.') + '+'.join(([motion] if motion and motion != '5' else []) + keys)


def classic_matches(observed, catalog):
    """A concrete source chord may satisfy a generic catalog punch/kick group."""
    if not observed or not catalog:
        return False
    if observed == catalog:
        return True
    source = CLASSIC.fullmatch(observed.upper())
    target = CLASSIC.fullmatch(catalog.upper())
    if not source or not target or source.groups()[:2] != target.groups()[:2]:
        return False
    generic = target['buttons']
    keys = source['buttons'].split('+')
    return (generic in ('P', 'PP', 'PPP', 'K', 'KK', 'KKK') and len(keys) == len(generic)
            and all(k in BUTTON_ORDER and k[-1] == generic[0] for k in keys))


def modern_paths(value):
    """Normalize explicit catalog and measured modern routes; retain alternatives."""
    if not isinstance(value, str) or not value.strip():
        return ()
    result = []
    text = value.upper().replace('空中', 'J.').replace('任意键', 'ANY').replace('任意鍵', 'ANY')
    text = text.translate(str.maketrans({'弱': 'L', '中': 'M', '强': 'H', '強': 'H'}))
    for route in text.split('或'):
        route = re.sub(r'\s+', '', route)
        match = re.fullmatch(r'(>?)(J\.)?((?:\[\d\]\d*|\d+)\+)?(.+)', route)
        if not match:
            continue
        followup, air, motion, buttons = match.groups()
        keys = buttons.split('+')
        if (len(keys) != len(set(keys)) or not all(k in MODERN_BUTTONS for k in keys)
                or keys == ['AUTO']):
            continue
        keys = [button for button in MODERN_BUTTONS if button in keys]
        result.append(followup + ('j.' if air else '') + (motion if motion and motion != '5+' else '') + '+'.join(keys))
    return tuple(dict.fromkeys(result))


def fat_explicit_route(ez):
    """Recognize a concrete ground route independently of its claimed classic input."""
    if not isinstance(ez, str):
        return None
    match = re.fullmatch(r'(?:(db|d|df|b|f)\+)?([LMH])', ez)
    if match:
        direction, button = match.groups()
        return FAT_DIRECTIONS[direction] + '+' + button if direction else button
    motion, _, button = ez.partition('+')
    if motion in FAT_MOTIONS and button in ('L', 'M', 'H'):
        return FAT_MOTIONS[motion] + '+' + button
    return None


def fat_modern_path(classic, mechanic, raw):
    """Only single, unconditional ground inputs, with explicit special strength."""
    if raw.get('moveType') != mechanic:
        return None
    route = fat_explicit_route(raw.get('ezCmd'))
    if not route:
        return None
    if mechanic == 'normal':
        if (re.fullmatch(r'(?:[12346]\+)?(?:LP|MP|HP|LK|MK|HK)', classic)
                and re.fullmatch(r'(?:[12346]\+)?[LMH]', route)):
            return route
    elif mechanic == 'special':
        match = re.fullmatch(r'(22|236|214|623|421|63214|41236)\+([LMH])[PK]', classic)
        if match and route == match[1] + '+' + match[2]:
            return route
    return None


def load_move_reference(path):
    """Index exact base-move command pairs; ambiguous duplicates are withheld."""
    if path is None:
        return {}, None
    if isinstance(path, dict):
        data = path
        payload = encode(data).encode()
    else:
        payload = Path(path).read_bytes()
        data = json.loads(payload)
    source = data.get('source', {})
    if (data.get('schema') != 1 or source.get('repository') != 'https://github.com/D4RKONION/FAT'
            or source.get('not_verified_against_installed_game') is not True
            or not re.fullmatch(r'[0-9a-f]{40}', source.get('commit') or '')):
        raise ValueError('Unsupported FAT move reference or missing provenance.')
    sha = digest(payload)
    groups = defaultdict(list)
    reverse = defaultdict(set)
    for row in data['moves']:
        if row.get('group') != 'normal':
            continue
        raw = row.get('raw') or {}
        classic = normalize_classic(raw.get('numCmd'))
        character = normalized_name(row.get('character'))
        if classic and character:
            groups[(character, classic)].append(row)
            ez = raw.get('ezCmd')
            if isinstance(ez, str):
                for route in ez.split(' / '):
                    path = fat_explicit_route(route)
                    if path:
                        reverse[(character, path)].add(classic)
    result = {}
    for key, rows in groups.items():
        if len(rows) != 1:
            continue
        row = rows[0]
        raw = row['raw']
        mechanic = raw.get('moveType')
        if (row.get('status') != 'reference_only' or row.get('runtime_action_id') is not None
                or row.get('game_build_verified') is not False
                or any(c in (row.get('name') or '') + (row.get('key') or '') for c in '()>')
                or any(FAT_PRECONDITION.search(note) for note in (raw.get('extraInfo') or []) if isinstance(note, str))):
            continue
        path = fat_modern_path(key[1], mechanic, raw)
        if path and len(reverse[(key[0], path)]) == 1:
            result[key] = {'source': 'FAT_reference_only', 'source_sha256': sha,
                           'source_commit': source['commit'], 'row_sha256': digest(encode(row).encode()),
                           'character': row['character'], 'group': row['group'], 'key': row['key'],
                           'numCmd': raw['numCmd'], 'ezCmd': raw['ezCmd'], 'mechanic': mechanic,
                           'modern': path}
    return result, sha


class ArchiveEvidence:
    """Recheck conditional evidence once against its archived native captures."""

    def __init__(self, root, catalog):
        self.root = Path(root)
        self.catalog = catalog
        self.build = None
        self.files = {}
        self.special = {}
        self.normal = {}
        meta_path = self.root / 'derived' / 'motion-index.json'
        if meta_path.is_file():
            meta = json.loads(meta_path.read_bytes())
            self.build = meta['build']
            index = self.root / meta['file']
            if index.is_file():
                db = sqlite3.connect(index.resolve().as_uri() + '?mode=ro', uri=True)
                try:
                    self.files.update({sha: (file, kind) for sha, file, kind in db.execute(
                        'SELECT sha,file,kind FROM captures WHERE build=?', (self.build,))})
                finally:
                    db.close()
        audit = self.root / 'derived' / 'special-audit.csv'
        if audit.is_file():
            with audit.open(encoding='utf-8-sig') as stream:
                for row in csv.DictReader(stream):
                    self.files[row['SHA256']] = (row['原始文件'], 'special')

    def read(self, sha):
        if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{64}', sha) or sha not in self.files:
            raise ValueError('Unknown local condition capture hash.')
        file, kind = self.files[sha]
        if Path(file).name != file:
            raise ValueError('Invalid archive capture filename.')
        payload = (self.root / 'raw' / file).read_bytes()
        if digest(payload) != sha:
            raise ValueError('Local condition capture hash changed.')
        return json.loads(payload), kind

    def special_observation(self, observation):
        from .control_evidence import observe, summarize_recipe

        sources = observation.get('sources') or []
        if len(set(sources)) < 2:
            return False
        records = []
        for sha in sources:
            if sha not in self.special:
                data, kind = self.read(sha)
                self.special[sha] = observe(data, self.build, sha) if kind == 'special' else None
            actual = self.special[sha]
            if not actual:
                return False
            records.append(actual)
        summary = summarize_recipe(records)
        if not summary:
            return False
        # Older summaries only recorded a single, stable body fingerprint.
        if 'body_by_source' not in observation and summary['body'] is not None:
            del summary['body_by_source']
        return summary == observation

    def normal_observation(self, observation, character_id, action):
        from .normal_control_evidence import capture_observations, summary

        reviewed = observation.get('reviewed_traces')
        legacy = 'reviewed_traces' not in observation
        traces = observation.get('traces') or []
        sources = observation.get('sources') or []
        if not traces or sorted(t['sha'] for t in traces) != sorted(sources):
            return False
        if not legacy and (not isinstance(reviewed, list) or not reviewed):
            return False
        style = observation.get('style')
        side = observation.get('slot')
        command = observation.get('command')
        if (style, side) not in (('classic', 2), ('modern', 1)):
            return False
        records = []
        seen = set()
        origins = set()
        for row in traces if legacy else reviewed:
            sha = row['sha']
            if sha in seen:
                return False
            seen.add(sha)
            if sha not in self.normal:
                self.normal[sha] = []
                data, kind = self.read(sha)
                self.normal[sha] = capture_observations(data, self.build, kind, sha)
            matching = [r for r in self.normal[sha]
                        if r['style'] == style and r['slot'] == side and r['command'] == command
                        and r['character'] == character_id and r['actions'][0] == action
                        and r['input_source_frame'] == row['input_source_frame']
                        and r['input_mask'] == row['input_mask']]
            if len(matching) != 1:
                return False
            actual = matching[0]
            if (actual['origin'] in origins or style == 'classic' and not actual['complete']
                    or legacy and (any(actual.get(k) != row.get(k) for k in ('segments', 'frames', 'complete'))
                                   or (not actual['complete'] and observation.get('complete') is not False))):
                return False
            origins.add(actual['origin'])
            records.append(actual)
        if len(records) < (2 if style == 'modern' else 1):
            return False
        rebuilt = summary(records)
        if legacy:
            if (observation.get('actions') != records[0]['actions']
                    or any(observation.get(k) is not None and observation[k] != rebuilt[k]
                           for k in ('clock', 'body', 'opponent', 'frames', 'samples'))):
                return False
        elif rebuilt != observation:
            return False
        return records

    def __call__(self, row):
        if not self.build or row.get('build') != self.build:
            return False
        name = normalized_name(row.get('character'))
        cid, _ = self.catalog.get(name, (None, {}))
        action = row['action_id']
        observations = row.get('observations')
        if not cid or not isinstance(observations, list) or not observations:
            return False
        conflict = row.get('evidence_kind') == 'observed_conflict'
        try:
            if row.get('evidence_strength') == 'native_input_readback_repeated_modern':
                from .normal_control_evidence import pair

                if (conflict or len(observations) != 2
                        or any(not isinstance(o, dict) for o in observations)
                        or [o.get('style') for o in observations] != ['classic', 'modern']):
                    return False
                records = [self.normal_observation(o, int(cid), action) for o in observations]
                if not all(records):
                    return False
                rebuilt = pair(name, self.build, *records)
                if not rebuilt:
                    return False
                if all('reviewed_traces' in o for o in observations):
                    return row == rebuilt
                # Legacy summaries omit unselected source coordinates. Keep only
                # their observed route when all promoted outcome claims are false.
                rebuilt['same_actor_motion_and_boxes'] = False
                rebuilt['same_action_clock'] = False
                if row.get('same_opponent') is False:
                    rebuilt['same_opponent'] = False
                rebuilt['observations'] = observations
                return row == rebuilt
            else:
                if name != 'ingrid' or not all(self.special_observation(o) for o in observations):
                    return False
                # Verify the pair's clock, geometry and conflict claims as well
                # as each input. Legacy stable bodies omit only the per-source map.
                from .control_evidence import paired
                captures = [self.special[sha] for o in observations for sha in o['sources']]
                candidates = paired(captures, self.build)
                for candidate in candidates:
                    for observed, supplied in zip(candidate['observations'], observations):
                        if 'body_by_source' not in supplied and observed['body'] is not None:
                            observed.pop('body_by_source')
                return row in candidates
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            return False


def index_evidence(rows, verifier=None):
    """Index explicitly supplied local condition evidence by source command and ID."""
    if not isinstance(rows, list):
        raise ValueError('Expected a list of condition evidence records.')
    result = defaultdict(list)
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Invalid condition evidence record.')
        character = normalized_name(row.get('character'))
        classic = normalize_classic(row.get('classic'))
        action = integer(row.get('action_id'), 1)
        conflict = row.get('evidence_kind') == 'observed_conflict'
        if not character or not classic or action is None:
            raise ValueError('Condition evidence requires character, classic notation and action_id.')
        if not conflict and not modern_paths(row.get('modern')):
            raise ValueError('Condition evidence requires an explicit modern input route.')
        if conflict and (not isinstance(row.get('observed_action_ids'), list)
                         or not row['observed_action_ids']):
            raise ValueError('Conflicting evidence requires observed_action_ids.')
        fingerprint = digest(encode(row).encode())
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        verified = bool(verifier and verifier(row))
        result[(character, classic, action)].append({**row, 'condition_source_verified': verified})
    return result


def load_catalog(path):
    if isinstance(path, dict):
        payload = encode(path).encode()
        catalog = path
    else:
        payload = Path(path).read_bytes()
        catalog = json.loads(payload)
    if catalog.get('schema') != 'footwork-coach.command-candidates.v1':
        raise ValueError('Unsupported command candidate catalog.')
    by_name = {}
    for cid, entry in catalog['characters'].items():
        name = normalized_name(entry['name'])
        if not name or name in by_name:
            raise ValueError('Ambiguous command catalog character name.')
        by_name[name] = (cid, entry['actions'])
    return by_name, digest(payload)


def classify_event(event, character, source_mode, catalog, evidence, references=None):
    """Check the independently supplied source label and named-character action."""
    action = integer(event.get('actionId'), 1)
    action_ids = event.get('actionIds')
    label = event.get('label')
    label_confidence = event.get('labelConfidence')
    classic = normalize_classic(label)
    mechanic = event.get('mechanic')
    source_confidence = event.get('confidence')
    catalog_id, actions = catalog.get(character, (None, {}))
    entry = actions.get(str(action)) if action is not None else None
    evidence_rows = evidence.get((character, classic, action), []) if classic and action else []
    result = {'classification': 'pending', 'reason': None, 'source_action_id': action,
              'source_action_ids': action_ids, 'source_label': label, 'label_confidence': label_confidence,
              'source_confidence': source_confidence, 'mechanic': mechanic, 'source_mode': source_mode,
              'character': character, 'catalog_character_id': catalog_id,
              'source_classic_normalized': classic, 'catalog_classic': entry.get('classic') if entry else None,
              'catalog_modern': entry.get('modern') if entry else None,
              'catalog_support': entry.get('support') if entry else None,
              'modern_candidates': [], 'condition_evidence': evidence_rows, 'reference_candidate': None,
              'caveats': []}

    def finish(classification, reason):
        result['classification'] = classification
        result['reason'] = reason
        return result

    if mechanic in STATE_MECHANICS:
        return finish('shared_state_observation', 'source_state_only_input_conversion_unverified')
    if label_confidence != 'high' or not classic:
        return finish('pending', 'missing_or_low_confidence_source_classic_label')
    if source_mode not in ('classic', 'modern'):
        return finish('pending', 'unknown_source_control_mode')
    if (not isinstance(action_ids, list) or not action_ids or action not in action_ids
            or any(integer(a, 1) is None for a in action_ids)):
        return finish('pending', 'missing_or_invalid_source_action_ids')
    if not entry:
        return finish('pending', 'source_action_id_missing_from_named_character_catalog')
    if not classic_matches(classic, normalize_classic(entry.get('classic'))):
        return finish('pending', 'source_label_conflicts_with_catalog_classic_command')
    if any(row.get('evidence_kind') == 'observed_conflict' for row in evidence_rows):
        verified_conflict = any(row.get('evidence_kind') == 'observed_conflict' and row.get('condition_source_verified')
                                for row in evidence_rows)
        return finish('pending', 'measured_classic_command_action_id_conflict' if verified_conflict else
                      'unverified_condition_conflict_requires_review')
    catalog_paths = modern_paths(entry.get('modern'))
    support = entry.get('support')
    related_paths = set()
    for related in action_ids:
        if related == action:
            continue
        other = actions.get(str(related))
        if other is None:
            result['caveats'].append('related_action_id_unmapped')
            continue
        other_paths = modern_paths(other.get('modern'))
        related_paths.update(other_paths)
        if (not classic_matches(classic, normalize_classic(other.get('classic')))
                or other.get('support') != support
                or (other_paths and catalog_paths and not set(other_paths) & set(catalog_paths))):
            return finish('pending', 'grouped_source_action_ids_have_conflicting_catalog_commands')
    measured_paths = tuple(dict.fromkeys(path for row in evidence_rows if row.get('condition_source_verified')
                                         for path in modern_paths(row.get('modern'))))
    if any(not row.get('condition_source_verified') for row in evidence_rows):
        result['caveats'].append('unverified_condition_evidence_not_used_for_conversion')
    if support not in ('classic_modern', 'classic_only', 'modern_only'):
        return finish('pending', 'unknown_catalog_control_support')
    if support == 'classic_only' and catalog_paths:
        return finish('pending', 'catalog_support_and_modern_path_conflict')
    if support == 'modern_only' and source_mode == 'classic':
        return finish('pending', 'source_control_conflicts_with_catalog_support')
    if support == 'classic_only' and source_mode == 'modern' and not measured_paths:
        return finish('pending', 'source_control_conflicts_with_catalog_support')
    result['modern_candidates'] = sorted(set(catalog_paths + measured_paths))
    if any('AUTO' in path for path in result['modern_candidates']):
        result['caveats'].append('auto_combo_requires_preceding_state_and_resource_check')
    if any('SP' in path for path in result['modern_candidates']):
        result['caveats'].append('simplified_input_strength_and_scaling_unverified')
    if classic.startswith('>') or any(path.startswith('>') for path in result['modern_candidates']):
        result['caveats'].append('followup_requires_preceding_state')
    if 'j.' in classic or any('j.' in path for path in result['modern_candidates']):
        result['caveats'].append('airborne_precondition_unverified')
    if '[' in classic:
        result['caveats'].append('charge_duration_unverified')
    if measured_paths:
        result['caveats'].append('measured_route_only_under_recorded_conditions')
        if any(isinstance(observation, dict) and (observation.get('complete') is False
               or any(trace.get('complete') is False for trace in observation.get('traces', [])))
               for row in evidence_rows if row.get('condition_source_verified')
               for observation in (row.get('observations') or [])):
            result['caveats'].append('measured_actor_segment_incomplete')
    result['caveats'] = sorted(set(result['caveats']))
    if support == 'modern_only':
        return (finish('modern_only_candidate', 'catalog_modern_only_label_and_id_agree')
                if result['modern_candidates'] else finish('pending', 'missing_modern_input_path'))
    if result['modern_candidates']:
        reason = 'label_and_id_agree_with_condition_evidence' if measured_paths else 'catalog_label_and_id_agree'
        return finish('dual_mode_candidate', reason)
    if support == 'classic_only':
        return finish('classic_only_candidate', 'explicit_catalog_classic_only_no_modern_route')
    reference = (references or {}).get((character, classic))
    raw_modern = entry.get('modern')
    # The roster probe planner already identifies unannotated conditional IDs.
    # A reference must not override those preconditions or missing/conflicting
    # evidence for another action in the same source event.
    reference_group = reference and all(
        related_entry and normalize_classic(related_entry.get('classic')) == classic
        and classify_native_command(related, classic)[0] in ('normal', 'ground')
        and not evidence.get((character, classic, related))
        and (related_entry.get('modern') is None or isinstance(related_entry['modern'], str)
             and (not related_entry['modern'].strip() or modern_paths(related_entry['modern'])))
        for related in action_ids for related_entry in (actions.get(str(related)),))
    if (reference and mechanic == reference['mechanic'] and classic == normalize_classic(entry.get('classic'))
            and (raw_modern is None or isinstance(raw_modern, str) and not raw_modern.strip()) and reference_group
            and (not related_paths or related_paths == {reference['modern']})):
        result['modern_candidates'] = [reference['modern']]
        result['reference_candidate'] = reference
        result['caveats'].append('fat_reference_only_current_build_and_action_unverified')
        result['caveats'].append('fat_reference_preconditions_unverified')
        if any(other_id != str(action) and normalize_classic(other.get('classic')) == classic
               for other_id, other in actions.items()):
            result['caveats'].append('fat_same_classic_command_multiple_action_ids_unverified')
        return finish('dual_mode_candidate', 'fat_reference_exact_command_candidate')
    return finish('pending', 'catalog_lists_both_modes_but_modern_input_path_missing')


SCHEMA = '''
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE control_replays(
    replay_id TEXT PRIMARY KEY, source_sha TEXT NOT NULL, parser_sha TEXT NOT NULL,
    payload_sha TEXT NOT NULL, source_clock_domain TEXT NOT NULL, source_timing TEXT,
    source_action_table_version TEXT
);
CREATE TABLE control_sides(
    replay_id TEXT NOT NULL REFERENCES control_replays(replay_id), side INTEGER NOT NULL,
    character TEXT NOT NULL, source_character_id INTEGER NOT NULL, source_mode TEXT,
    qualified INTEGER, cohort_side_verified INTEGER NOT NULL, eligible_fighter_ids_json TEXT NOT NULL,
    PRIMARY KEY(replay_id, side)
);
CREATE TABLE control_mappings(
    mapping_id INTEGER PRIMARY KEY, signature TEXT NOT NULL UNIQUE, character TEXT NOT NULL,
    source_mode TEXT, source_action_id INTEGER, source_action_ids_json TEXT,
    source_label TEXT, label_confidence TEXT, source_confidence TEXT, mechanic TEXT,
    catalog_character_id TEXT, source_classic_normalized TEXT, catalog_classic TEXT,
    catalog_modern TEXT, catalog_support TEXT, modern_candidates_json TEXT NOT NULL,
    classification TEXT NOT NULL, reason TEXT NOT NULL, caveats_json TEXT NOT NULL,
    reference_candidate_json TEXT
);
CREATE TABLE control_events(
    replay_id TEXT NOT NULL, source_event_index INTEGER NOT NULL, side INTEGER NOT NULL,
    source_round INTEGER, source_event_id TEXT, source_frame INTEGER, source_end_frame INTEGER,
    source_seconds REAL, source_detail TEXT, source_outcome TEXT,
    mapping_id INTEGER NOT NULL REFERENCES control_mappings(mapping_id),
    PRIMARY KEY(replay_id, source_event_index),
    FOREIGN KEY(replay_id,side) REFERENCES control_sides(replay_id,side)
);
CREATE TABLE condition_evidence(
    evidence_id TEXT PRIMARY KEY, character TEXT NOT NULL, classic TEXT NOT NULL,
    action_id INTEGER NOT NULL, modern TEXT, evidence_kind TEXT NOT NULL,
    source_verified INTEGER NOT NULL, evidence_json TEXT NOT NULL
);
CREATE TABLE mapping_evidence(
    mapping_id INTEGER NOT NULL REFERENCES control_mappings(mapping_id),
    evidence_id TEXT NOT NULL REFERENCES condition_evidence(evidence_id),
    PRIMARY KEY(mapping_id, evidence_id)
);
CREATE INDEX control_events_by_mapping ON control_events(mapping_id);
CREATE INDEX control_mappings_by_character ON control_mappings(character,classification);
CREATE VIEW ranked_control_events AS
SELECT e.*, s.character, s.source_character_id, s.source_mode, s.qualified, s.cohort_side_verified,
       s.eligible_fighter_ids_json, r.source_sha, r.source_clock_domain, r.source_timing,
       r.source_action_table_version, m.source_action_id, m.source_action_ids_json,
       m.source_label, m.label_confidence, m.source_confidence, m.mechanic,
       m.catalog_character_id, m.source_classic_normalized, m.catalog_classic, m.catalog_modern,
       m.catalog_support, m.modern_candidates_json, m.classification, m.reason, m.caveats_json,
       m.reference_candidate_json,
       0 AS native_action_verified, 0 AS damage_transfer_allowed, 0 AS frame_transfer_allowed,
       0 AS auto_execution_allowed
FROM control_events e
JOIN control_replays r USING(replay_id)
JOIN control_sides s ON s.replay_id=e.replay_id AND s.side=e.side
JOIN control_mappings m USING(mapping_id);
'''


def json_value(value):
    return value if value is None or isinstance(value, (str, int, float)) else encode(value)


def event_key(event, character, source_mode):
    """All event fields read by classify_event. Keep JSON types and ID ordering."""
    return encode([character, source_mode, event.get('actionId'), event.get('actionIds'),
                   event.get('label'), event.get('labelConfidence'), event.get('confidence'),
                   event.get('mechanic')]).encode()


def store_mapping(db, mapping):
    # Distinct input keys can still yield the same mapping, including after LRU eviction.
    signature = digest(encode(mapping).encode())
    existing = db.execute('SELECT mapping_id FROM control_mappings WHERE signature=?', (signature,)).fetchone()
    if existing:
        return existing[0]
    values = [mapping[name] for name in ('character', 'source_mode', 'source_action_id')]
    values.append(encode(mapping['source_action_ids']))
    values += [json_value(mapping[name]) for name in ('source_label', 'label_confidence',
              'source_confidence', 'mechanic', 'catalog_character_id', 'source_classic_normalized',
              'catalog_classic', 'catalog_modern', 'catalog_support')]
    values += [encode(mapping['modern_candidates']), mapping['classification'], mapping['reason'], encode(mapping['caveats'])]
    values.append(json_value(mapping['reference_candidate']))
    mapping_id = db.execute('''INSERT INTO control_mappings VALUES (
        NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', [signature, *values]).lastrowid
    for row in mapping['condition_evidence']:
        body = encode(row)
        evidence_id = digest(body.encode())
        verified = bool(row.get('condition_source_verified'))
        kind = row.get('evidence_kind', 'measured_route') if verified else 'unverified_condition'
        db.execute('INSERT OR IGNORE INTO condition_evidence VALUES (?,?,?,?,?,?,?,?)',
                   (evidence_id, mapping['character'], mapping['source_classic_normalized'], mapping['source_action_id'],
                    row.get('modern'), kind, int(verified), body))
        db.execute('INSERT OR IGNORE INTO mapping_evidence VALUES (?,?)', (mapping_id, evidence_id))
    return mapping_id


def selected_sides(doc, refs, characters):
    """Both purchased sides share the source; unqualified sides never get a rank credit."""
    selected = {}
    players = doc['identity']['players']
    for char, fighters in refs.items():
        matching = {p['side']: p for p in players if SFSTATS_CHARACTERS.get(p['source_character_id']) == char}
        if not matching or any(side is not None and side not in matching for side in fighters.values()):
            raise ValueError('Ranked reference character/side conflicts with the source track.')
    for player in players:
        side = player['side']
        char = SFSTATS_CHARACTERS.get(player['source_character_id'])
        if char not in characters:
            continue
        fighters = refs.get(char, {})
        certain = sorted(uid for uid, known in fighters.items() if known == side)
        uncertain = sorted(uid for uid, known in fighters.items() if known is None)
        qualified = 1 if certain else None if uncertain else 0
        selected[side] = (char, player, qualified, bool(certain), certain or uncertain)
    return selected


def read_track(row):
    payload = row['observations_zlib']
    if digest(payload) != row['payload_sha']:
        raise ValueError(f'Invalid ranked track payload hash for {row["replay_id"]}.')
    doc = json.loads(zlib.decompress(payload))
    if (doc.get('schema') != OBSERVATION_SCHEMA or doc['identity']['replay_id'] != row['replay_id']
            or doc['source']['sha256'] != row['source_sha']):
        raise ValueError(f'Ranked track identity mismatch for {row["replay_id"]}.')
    return doc


def build_index(source, output, catalog, catalog_sha, evidence, characters, references, reference_sha):
    refs = defaultdict(dict)
    for row in source.execute('SELECT character,replay_id,player_sides_json FROM ranked_refs'):
        if row['character'] in characters:
            refs[row['replay_id']][row['character']] = json.loads(row['player_sides_json'])
    # Catalog, evidence and reference inputs are fixed only within this build.
    # Never cache event clocks, outcomes, qualification or the source document.
    event_cache = OrderedDict()
    counts = Counter()
    modes = Counter()
    cohorts = Counter()
    output.executescript(SCHEMA)
    output.execute('INSERT INTO settings VALUES (?,?)', ('catalog_sha256', catalog_sha))
    if reference_sha:
        output.execute('INSERT INTO settings VALUES (?,?)', ('fat_move_reference_sha256', reference_sha))
    output.execute('INSERT INTO settings VALUES (?,?)', ('scope', 'source observations and conditional input candidates only'))
    output.execute('INSERT INTO settings VALUES (?,?)', ('native_action_damage_frame_execution_verified', 'false'))
    for row in source.execute('SELECT * FROM ranked_tracks ORDER BY replay_id'):
        replay = row['replay_id']
        if replay not in refs:
            continue
        doc = read_track(row)
        sides = selected_sides(doc, refs[replay], characters)
        clock_domain = doc['clocks']['report_events']['domain']
        output.execute('INSERT INTO control_replays VALUES (?,?,?,?,?,?,?)',
                       (replay, row['source_sha'], row['parser_sha'], row['payload_sha'], clock_domain,
                        doc['source']['timing'], json_value(doc['source']['action_table_version'])))
        for side, (character, player, qualified, verified, fighters) in sides.items():
            output.execute('INSERT INTO control_sides VALUES (?,?,?,?,?,?,?,?)',
                           (replay, side, character, player['source_character_id'], player['source_controls'],
                            qualified, int(verified), encode(fighters)))
        section = doc['observations']['actions']['source'] or {}
        for index, event in enumerate(section.get('events', [])):
            if not isinstance(event, dict) or integer(event.get('player'), 1) not in sides:
                continue
            side = event['player']
            character, player, qualified, _, _ = sides[side]
            mode = player['source_controls']
            key = event_key(event, character, mode)
            if key in event_cache:
                mapping_id, classification = event_cache[key]
                event_cache.move_to_end(key)
            else:
                mapping = classify_event(event, character, mode, catalog, evidence, references)
                mapping_id = store_mapping(output, mapping)
                classification = mapping['classification']
                if EVENT_CACHE_LIMIT and len(key) <= EVENT_KEY_BYTES:
                    if len(event_cache) >= EVENT_CACHE_LIMIT:
                        event_cache.popitem(last=False)
                    event_cache[key] = mapping_id, classification
            output.execute('INSERT INTO control_events VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                           (replay, index, side, integer(event.get('round')), json_value(event.get('id')),
                            integer(event.get('frame')), integer(event.get('endFrame')), json_value(event.get('seconds')),
                            json_value(event.get('detail')), json_value(event.get('outcome')), mapping_id))
            counts[classification] += 1
            modes[str(mode)] += 1
            cohorts['qualified' if qualified == 1 else 'unqualified' if qualified == 0 else 'unknown_side'] += 1
    track_count = output.execute('SELECT count(*) FROM control_replays').fetchone()[0]
    if track_count != len(refs):
        raise ValueError('Ranked references include a missing shared track.')
    return {'unique_tracks': track_count,
            'source_sides': output.execute('SELECT count(*) FROM control_sides').fetchone()[0],
            'source_events': sum(counts.values()), 'classifications': dict(counts), 'source_modes': dict(modes),
            'source_events_by_cohort': dict(cohorts),
            'unique_mappings': output.execute('SELECT count(*) FROM control_mappings').fetchone()[0],
            'catalog_sha256': catalog_sha,
            'fat_reference_sha256': reference_sha,
            'fat_reference_events': output.execute('SELECT count(*) FROM ranked_control_events WHERE reference_candidate_json IS NOT NULL').fetchone()[0],
            'used_condition_evidence': output.execute('SELECT count(*) FROM condition_evidence').fetchone()[0],
            'verified_condition_evidence': output.execute('SELECT count(*) FROM condition_evidence WHERE source_verified=1').fetchone()[0],
            'native_alignment_verified': False, 'auto_execution_allowed': False}


def materialize(ranked_db, controls_db, *, catalog=CATALOG, condition_evidence=None, characters=None,
                evidence_verifier=None, reference=MOVE_REFERENCE):
    """Read the existing ranked DB once and atomically replace an independent derived DB."""
    source_path = Path(ranked_db).resolve()
    destination = Path(controls_db).resolve()
    if source_path == destination:
        raise ValueError('The independent controls database must differ from the ranked database.')
    if not source_path.is_file():
        raise ValueError('Missing ranked_tracks database.')
    command_catalog, catalog_sha = load_catalog(catalog)
    references, reference_sha = load_move_reference(reference)
    rows = condition_evidence or []
    if isinstance(rows, dict):
        rows = [row for group in rows.values() for row in group]
    verifier = evidence_verifier or (ArchiveEvidence(source_path.parent.parent, command_catalog) if rows else None)
    evidence = index_evidence(rows, verifier)
    if characters is None:
        roster_path = source_path.parent.parent / 'derived' / 'roster.json'
        if roster_path.is_file():
            roster = json.loads(roster_path.read_bytes())['characters']
            characters = [r['name'] for cid, r in roster.items() if cid != 'common']
        else:
            characters = [cid for cid in SFSTATS_CHARACTERS if cid <= 32]
    selected = {selected_character(c) for c in characters}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix='.ranked-controls-', delete=False) as stream:
        temporary = Path(stream.name)
    source = output = None
    try:
        source = sqlite3.connect(source_path.as_uri() + '?mode=ro', uri=True, timeout=30)
        source.row_factory = sqlite3.Row
        output = sqlite3.connect(temporary)
        source.execute('BEGIN')
        output.execute('PRAGMA foreign_keys=ON')
        with output:
            result = build_index(source, output, command_catalog, catalog_sha, evidence, selected, references,
                                 reference_sha)
        output.close()
        os.replace(temporary, destination)
        return result
    finally:
        if output is not None:
            output.close()
        if source is not None:
            source.close()
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Ranked folder or build archive containing ranked/')
    parser.add_argument('--output', type=Path, help='Independent derived SQLite output path')
    parser.add_argument('--catalog', type=Path, default=CATALOG)
    parser.add_argument('--reference', type=Path, default=MOVE_REFERENCE,
                        help='Local, reference-only FAT move command catalog')
    parser.add_argument('--evidence', type=Path, action='append', default=[],
                        help='JSON list of local condition evidence records (repeatable)')
    args = parser.parse_args()
    root = args.root.resolve()
    folder = root / 'ranked' if (root / 'ranked').is_dir() else root
    roster_path = folder.parent / 'derived' / 'roster.json'
    characters = None
    if roster_path.is_file():
        roster = json.loads(roster_path.read_bytes())['characters']
        characters = [row['name'] for cid, row in roster.items() if cid != 'common']
    try:
        evidence = []
        for path in args.evidence:
            rows = json.loads(path.read_bytes())
            if not isinstance(rows, list):
                raise ValueError('Each condition evidence file must contain a JSON list.')
            evidence.extend(rows)
        result = materialize(folder / 'ranked.sqlite3', args.output or folder / 'controls.sqlite3',
                             catalog=args.catalog, condition_evidence=evidence, characters=characters,
                             reference=args.reference)
    except (OSError, ValueError, sqlite3.Error, zlib.error) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
