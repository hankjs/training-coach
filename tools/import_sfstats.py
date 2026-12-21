#!/usr/bin/env python3
"""Import a locally saved public SFStats page/export as unverified observations.

No network, JavaScript execution, action mapping or game input is performed here.
Source clocks, units, confidence and opaque input masks intentionally stay separate.
"""
import argparse
import copy
import hashlib
import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit


SCHEMA = 'footwork-coach.observations.v1'
REPORT_KIND = 'sfstats-replay-review'
MAX_BYTES = 32 * 1024 * 1024


class ImportFailure(ValueError):
    pass


def reject_constant(value):
    raise ImportFailure(f'Non-finite JSON number is not supported: {value}')


def loads(text):
    return json.loads(text, parse_constant=reject_constant)


class ScriptCollector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.scripts = []
        self.parts = None

    def handle_starttag(self, tag, attrs):
        if tag == 'script':
            self.parts = []

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self.parts is not None:
            self.scripts.append(''.join(self.parts))
            self.parts = None


def html_values(text):
    """Read observed JSON containers in SSR HTML; never evaluate page code.

    Only the inspected JSON form of Next flight rows is supported. Other flight
    encodings are skipped; a missing report causes a visible import failure.
    """
    parser = ScriptCollector()
    parser.feed(text)
    decoder = json.JSONDecoder(parse_constant=reject_constant)
    chunks = []
    values = []
    for script in parser.scripts:
        stripped = script.strip()
        if stripped.startswith(('{', '[')):
            try:
                values.append(loads(stripped))
            except json.JSONDecodeError:
                pass
        for match in re.finditer(r'self\.__next_f\.push\(\s*', script):
            try:
                row, _ = decoder.raw_decode(script, match.end())
            except json.JSONDecodeError:
                continue
            if isinstance(row, list) and len(row) == 2 and row[0] == 1 and isinstance(row[1], str):
                chunks.append(row[1])
    for row in ''.join(chunks).splitlines():
        row_id, separator, payload = row.partition(':')
        if not separator or not re.fullmatch(r'[0-9a-fA-F]+', row_id):
            continue
        if not payload.startswith(('{', '[')):
            continue
        try:
            values.append(loads(payload))
        except json.JSONDecodeError:
            continue
    return values


def dictionaries(values):
    stack = [(value, 0) for value in values]
    visited = 0
    while stack:
        value, depth = stack.pop()
        visited += 1
        if depth > 100 or visited > 500_000:
            raise ImportFailure('Input nesting or node count exceeds the import limit.')
        if isinstance(value, dict):
            yield value
            stack.extend((item, depth + 1) for item in value.values() if isinstance(item, (dict, list)))
        elif isinstance(value, list):
            stack.extend((item, depth + 1) for item in value if isinstance(item, (dict, list)))


def select_report(values):
    reports = {}
    jobs = {}
    for value in dictionaries(values):
        if value.get('kind') == REPORT_KIND:
            key = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
            reports[key] = value
        analysis = value.get('analysis')
        if isinstance(analysis, dict) and isinstance(analysis.get('report'), dict):
            report = analysis['report']
            if report.get('kind') == REPORT_KIND:
                key = json.dumps(report, sort_keys=True, ensure_ascii=False, allow_nan=False)
                jobs[key] = value
    if not reports:
        raise ImportFailure('No ready SFStats replay report found. Save a replay page or analysis JSON.')
    if len(reports) != 1:
        raise ImportFailure('Multiple distinct reports found; import one replay/export at a time.')
    key, report = next(iter(reports.items()))
    return report, jobs.get(key)


def require_mapping(value, name):
    if not isinstance(value, dict):
        raise ImportFailure(f'{name} must be an object.')
    return value


def validate_report(report, job):
    if report.get('schemaVersion') != 1:
        raise ImportFailure('Unsupported SFStats report schemaVersion; no best-effort conversion.')
    if not isinstance(report.get('replayId'), str) or not report['replayId']:
        raise ImportFailure('Missing replayId.')
    for name in ('actions', 'inputs'):
        if report.get(name) is None:
            continue
        section = require_mapping(report[name], name)
        expected = {'actions': 'observed-action-ids', 'inputs': 'observed-input-transitions'}[name]
        if section.get('semantics') != expected:
            raise ImportFailure(f'Unsupported {name} semantics.')
        if not isinstance(section.get('events'), list):
            raise ImportFailure(f'{name}.events must be a list.')
    if report.get('timeline') is not None:
        timeline = require_mapping(report['timeline'], 'timeline')
        if timeline.get('version') != 1:
            raise ImportFailure('Unsupported timeline version.')
        if not isinstance(timeline.get('players'), list):
            raise ImportFailure('timeline.players must be a list.')
        if not all(isinstance(player, dict) and player.get('player') in (1, 2) for player in timeline['players']):
            raise ImportFailure('Invalid timeline player records.')
        if len({player['player'] for player in timeline['players']}) != len(timeline['players']):
            raise ImportFailure('Duplicate timeline player tracks.')
    if job:
        analysis = job.get('analysis', {})
        if analysis.get('status') not in (None, 'ready'):
            raise ImportFailure('Source analysis is not ready.')
        if job.get('replayId') not in (None, report['replayId']):
            raise ImportFailure('Job and report replay IDs disagree.')
        scenarios = job.get('scenarios')
        if scenarios is not None:
            require_mapping(scenarios, 'scenarios')
            if scenarios.get('kind') != 'sfstats-scenarios' or scenarios.get('schemaVersion') != 1:
                raise ImportFailure('Unsupported scenarios schema.')
            if scenarios.get('replayId') not in (None, report['replayId']):
                raise ImportFailure('Scenarios and report replay IDs disagree.')
            if not isinstance(scenarios.get('records'), list):
                raise ImportFailure('scenarios.records must be a list.')


def checked_url(url):
    if url is None:
        return None
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc != 'sfstats.app' or parsed.username or parsed.password:
        raise ImportFailure('Source URL must be a public HTTPS URL at sfstats.app.')
    if parsed.query or parsed.fragment:
        raise ImportFailure('Use a public page URL without query parameters or fragments.')
    return url


def normalize(report, job=None, *, digest, source_url=None, received_utc=None):
    validate_report(report, job)
    job = job or {}
    analysis = job.get('analysis') or {}
    actions = report.get('actions') or {}
    inputs = report.get('inputs') or {}
    timeline = report.get('timeline')
    scenarios = job.get('scenarios')
    reasons = ['Game build and local action mappings have not been verified.',
               'Source clocks have not been anchored to native simulation ticks.',
               'Input masks are opaque; their encoding, holds and completeness are unverified.',
               'Observed choices and source confidence do not prove counterfactual outcomes.']
    if report.get('timing') == 'estimated-60fps':
        reasons.append('Source video timing is estimated, not native-frame precision.')
    if report.get('truncated') is not False or (timeline and timeline.get('truncated') is not False):
        reasons.append('At least one source completeness/truncation flag is missing or not false.')
    if inputs.get('unreliableChordPlayers'):
        reasons.append('Source marks simultaneous-input observations as unreliable for some players.')
    if any((report.get('omittedEvents') or 0, actions.get('omittedEvents') or 0, inputs.get('omittedEvents') or 0)):
        reasons.append('Source reports omitted observations.')
    players = []
    for side in (1, 2):
        players.append({'side': side,
                        'source_character_id': (actions.get('characters') or {}).get(str(side)),
                        'source_controls': (actions.get('controls') or {}).get(str(side)),
                        'style': None})
    result = {
        'schema': SCHEMA,
        'purpose': 'offline_research_observations',
        'source': {'provider': 'SFStats', 'url': checked_url(source_url), 'sha256': digest,
                   'received_utc': received_utc or datetime.now(timezone.utc).isoformat(),
                   'job_id': job.get('id'), 'parser_version': analysis.get('parserVersion'),
                   'report_schema_version': report['schemaVersion'],
                   'action_table_version': actions.get('tableVersion'),
                   'timing': report.get('timing'),
                   'sample_count': report.get('sampleCount'),
                   'truncated': report.get('truncated'),
                   'omitted_events': {'report': report.get('omittedEvents'),
                                      'actions': actions.get('omittedEvents'),
                                      'input_transitions': inputs.get('omittedEvents')}},
        'identity': {'replay_id': report['replayId'], 'game_build': None, 'players': players},
        'evidence': {'tier': 'observed', 'native_alignment_verified': False,
                     'local_action_mapping_verified': False, 'counter_options_verified': False,
                     'auto_execution_allowed': False, 'limitations': reasons},
        'clocks': {
            'report_events': {'domain': 'source_round_frame_unverified',
                              'video_offset_seconds_raw': report.get('videoOffsetSeconds'),
                              'conversion_to_native_frame': None},
            'timeline': {'domain': 'source_capture_frame_unverified',
                         'fps_hint': timeline.get('fps') if timeline else None,
                         'frame_offset_seconds_raw': timeline.get('frameOffsetSeconds') if timeline else None,
                         'rounds_raw': copy.deepcopy(timeline.get('rounds')) if timeline else None,
                         'conversion_to_native_frame': None},
            'scenarios': {'domain': 'source_scenario_frame_unverified', 'conversion_to_native_frame': None}},
        'observations': {
            'actions': {'clock': 'report_events', 'source': copy.deepcopy(report.get('actions'))},
            'input_transitions': {'clock': 'report_events', 'source': copy.deepcopy(report.get('inputs'))},
            'health_events': {'clock': 'report_events', 'source': copy.deepcopy(report.get('events'))},
            'combos': {'clock': 'report_events', 'source': copy.deepcopy(report.get('combos'))},
            'timeline': {'clock': 'timeline', 'source': copy.deepcopy(timeline),
                         'units': {'x': 'source_units_unverified', 'hp': 'source_units_unverified',
                                   'drive': 'source_units_unverified', 'super': 'source_units_unverified'},
                         'input_mask_encoding': None, 'input_stream_complete': None,
                         'action_tuple_encoding': None},
            'scenarios': {'clock': 'scenarios', 'source': copy.deepcopy(scenarios),
                          'distance_unit': 'source_units_unverified',
                          'context_resource_units': 'source_units_unverified'}}}
    return result


def import_bytes(data, *, source_url=None, received_utc=None):
    if len(data) > MAX_BYTES:
        raise ImportFailure('Input exceeds the 32 MiB import limit.')
    text = data.decode('utf-8-sig')
    if text.lstrip().startswith(('{', '[')):
        try:
            values = [loads(text)]
        except json.JSONDecodeError as exc:
            raise ImportFailure(f'Invalid JSON: {exc}') from exc
    else:
        values = html_values(text)
    report, job = select_report(values)
    return normalize(report, job, digest=hashlib.sha256(data).hexdigest(),
                     source_url=source_url, received_utc=received_utc)


def summary(document):
    obs = document['observations']
    actions = obs['actions']['source'] or {}
    inputs = obs['input_transitions']['source'] or {}
    timeline = obs['timeline']['source'] or {}
    scenarios = obs['scenarios']['source'] or {}
    return {'schema': document['schema'], 'replay_id': document['identity']['replay_id'],
            'action_events': len(actions.get('events', [])),
            'input_transition_events': len(inputs.get('events', [])),
            'scenario_records': len(scenarios.get('records', [])),
            'timeline_players': len(timeline.get('players', [])),
            'has_opaque_input_masks': any('inputs' in player for player in timeline.get('players', [])),
            'auto_execution_allowed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='Locally saved SFStats HTML or report/job JSON')
    parser.add_argument('--output', '-o', required=True, type=Path, help='Research JSON output; not a runtime rule pack')
    parser.add_argument('--source-url', help='Public page URL for provenance; no URL is fetched')
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        parser.exit(1, 'Input and output must differ.\n')
    try:
        # Limit the read itself, including for unexpectedly large local inputs.
        with args.input.open('rb') as stream:
            data = stream.read(MAX_BYTES + 1)
        document = import_bytes(data, source_url=args.source_url)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        parser.exit(1, f'Import failed: {exc}\n')
    print(json.dumps({'output': str(args.output.resolve()), **summary(document)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
