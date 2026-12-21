#!/usr/bin/env python3
"""Fetch public data snapshots or rebuild an identical runtime pack offline.

Only JSON/text data is downloaded. No remote source code is executed. Time windows
describe upstream commit times, not the time a match was played. Publication and
the optional launch updater use this same command and runtime schema.
"""
import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import re
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
try:
    from compile_curriculum import compile_curriculum
except ModuleNotFoundError:
    from tools.compile_curriculum import compile_curriculum

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'footwork-coach.knowledge.v1'
MAX_BYTES = 16 * 1024 * 1024


def timestamp(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def loads(data):
    def bad(value):
        raise ValueError('Non-finite JSON number: ' + value)
    return json.loads(data, parse_constant=bad)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def fetch(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in {'api.github.com', 'raw.githubusercontent.com'}:
        raise ValueError('Unapproved data host')
    req = urllib.request.Request(url, headers={'User-Agent': 'SF6-Training-Coach-Data/1', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=20) as response:
        if urllib.parse.urlsplit(response.url).hostname != parsed.hostname:
            raise ValueError('Unexpected redirect')
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError('Data file exceeds limit')
    return data


def commits(source, until, since=None):
    query = {'path': source['change_path'], 'until': until, 'per_page': 100 if since else 1}
    if since:
        query['since'] = since
    rows = []
    for page in range(1, 21):
        query['page'] = page
        result = loads(fetch('https://api.github.com/repos/' + source['repository'] + '/commits?' + urllib.parse.urlencode(query)))
        if not isinstance(result, list):
            raise ValueError('Invalid commit response')
        for row in result:
            sha = row.get('sha', '')
            if not re.fullmatch('[0-9a-f]{40}', sha):
                raise ValueError('Invalid source revision')
            date = row['commit']['committer']['date']
            if timestamp(date) > timestamp(until) or (since and timestamp(date) < timestamp(since)):
                raise ValueError('Source returned a commit outside requested time window')
            rows.append({'revision': sha, 'updated_at': date})
        if len(result) < query['per_page'] or not since:
            return rows
    raise ValueError('Commit window too large; choose a later --since')


def input_routes(section):
    """Keep bounded structural provenance; a route is still an untested recipe.

    Display labels alone are insufficient to synthesize Modern inputs. Preserve
    the source's actual profile and button/direction evidence for the runtime's
    much narrower recipe compiler. Do not promote inherited/assist suggestions.
    """
    if not isinstance(section, dict):
        raise ValueError('Invalid structural input section')
    rows = section.get('routes')
    if rows is None:
        rows = []
    if not isinstance(rows, list) or len(rows) > 64:
        raise ValueError('Invalid structural input routes')
    keys = ('profile', 'character', 'owner_action_id', 'trigger_index', 'command_no', 'command_index',
            'raw_button_mask', 'raw_button_condition', 'raw_direction_inputs',
            'raw_dc_exc_flags', 'raw_ng_key_flags', 'visible_direction', 'visible_button',
            'source', 'confidence', 'direct_evidence', 'inherited', 'inheritance_evidence',
            'inherited_from_action_id', 'inheritance_reason', 'rebind', 'rebound', 'rebind_evidence', 'rebind_reason',
            'community', 'community_evidence', 'community_semantic_evidence', 'community_semantic_reason',
            'runtime_common_evidence', 'official_semantic_evidence',
            'assist_combo_evidence', 'assist_strength', 'assist_input_stage',
            'charge_context_evidence', 'charge_context_profile', 'charge_context_direction',
            'charge_context_manual_direction', 'charge_context_direction_profile', 'charge_context_command_no',
            'charge_context_command_index', 'charge_context_notation', 'charge_context_source_action_id',
            'charge_context_source_trigger_indices', 'charge_context_relation', 'charge_context_reason',
            'super_shortcut_direction_evidence', 'super_shortcut_direction_profile',
            'super_shortcut_direction', 'super_shortcut_direction_notation', 'super_shortcut_direction_reason')
    out = []
    for row in rows:
        if not isinstance(row, dict) or len(encoded(row)) > 16384:
            raise ValueError('Invalid structural input route')
        route = {key: row[key] for key in keys if key in row}
        directions = route.get('raw_direction_inputs', [])
        if not isinstance(directions, list) or len(directions) > 32:
            raise ValueError('Invalid structural direction route')
        out.append(route)
    return out


def command_catalog(raw, lock, sources):
    characters = {}
    for spec in lock['files']:
        if 'character_id' not in spec:
            continue
        actions = loads(raw[spec['local']])
        if not isinstance(actions, dict) or not actions:
            raise ValueError('Invalid command catalogue')
        out = {}
        for key, value in actions.items():
            if key.startswith('_'):
                continue  # Source metadata, never an action candidate.
            if not key.isdigit() or not isinstance(value, dict):
                raise ValueError('Invalid action candidate: ' + spec['local'] + '/' + key)
            classic = value.get('classic_command') or {}
            modern = value.get('simple_command') or {}
            motion = value.get('motion_command') or {}
            out[key] = {'classic': classic.get('display'), 'modern': modern.get('display'),
                        'motion': motion.get('display'),
                        'support': value.get('control_support'), 'source': value.get('source'),
                        'ownership': value.get('ownership'),
                        # The vendor stores actual structural routes on the
                        # action, not inside its display-only command labels.
                        # The runtime still strictly selects eligible sprt
                        # routes; norm/assist/charge entries are not promoted.
                        'modern_routes': input_routes(value),
                        'modern_display_routes': input_routes(modern),
                        'motion_routes': input_routes(motion)}
        meta = actions.get('_meta') or {}
        for field in ('fighter_id',):
            if meta.get(field) is not None and str(meta[field]) != spec['character_id']:
                raise ValueError('Command character identity mismatch: ' + spec['local'])
        characters[spec['character_id']] = {'name': spec['character'], 'actions': out,
            'source_metadata': {k: meta.get(k) for k in ('schema', 'generated_at', 'ac_sha256', 'bcm_sha256')}}
    return {'schema': 'footwork-coach.command-candidates.v1', 'source_revision': sources['sf6_tools']['revision'],
            'runtime_verified': False, 'counter_pairs_verified': 0, 'characters': characters}


def normalize(raw, lock, sources, window, downloaded_at, previous):
    frames = loads(raw['FAT/SF6FrameData.json'])
    combos = loads(raw['FAT/SF6Combos.json'])
    details = loads(raw['FAT/SF6GameDetails.json'])
    if not all(isinstance(x, dict) and x for x in (frames, combos, details)):
        raise ValueError('Invalid FAT data')
    moves, routes = [], []
    for character, entry in frames.items():
        if not isinstance(entry, dict) or not isinstance(entry.get('moves'), dict):
            raise ValueError('Invalid frame character')
        for group, rows in entry['moves'].items():
            if not isinstance(rows, dict):
                raise ValueError('Invalid frame group')
            for key, row in rows.items():
                if not isinstance(row, dict):
                    raise ValueError('Invalid move row')
                moves.append({'character': character, 'group': group, 'key': key,
                              'name': row.get('moveName', key), 'raw': row, 'status': 'reference_only',
                              'runtime_action_id': None, 'game_build_verified': False,
                              'counter_options_verified': False})
    for character, groups in combos.items():
        if not isinstance(groups, dict):
            raise ValueError('Invalid combo character')
        for category, rows in groups.items():
            if not isinstance(rows, list):
                raise ValueError('Invalid combo category')
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get('input'), str) or not row['input'].strip():
                    raise ValueError('Invalid combo route')
                route_id = hashlib.sha256(encoded([character, category, row])).hexdigest()[:24]
                routes.append({'id': 'fat:' + route_id, 'character': character, 'category': category,
                               'input': row['input'], 'damage': row.get('dmg'), 'drive': row.get('drive'),
                               'super': row.get('super'), 'notes': row.get('notes', ''),
                               'source': 'fat', 'source_revision': sources['fat']['revision'],
                               'status': 'source_candidate', 'control_style': 'classic_notation',
                               'runtime_verified': False, 'executable': False})
    commands = command_catalog(raw, lock, sources)
    if not moves or not routes or not commands['characters']:
        raise ValueError('Empty knowledge pack')
    counts = {'move_characters': len(frames), 'moves': len(moves), 'route_characters': len(combos),
              'routes': len(routes), 'command_characters': len(commands['characters']),
              'commands': sum(len(c['actions']) for c in commands['characters'].values()), 'verified_counter_pairs': 0}
    return {'schema': SCHEMA, 'sources': sources, 'window': window,
            'downloaded_at': downloaded_at, 'previous_downloaded_at': previous,
            'coverage': counts, 'moves': moves, 'routes': routes, 'commands': commands,
            'game_details': details, 'curriculum': compile_curriculum(frames, commands, sources),
            'runtime_verified': False}


def execute(args, get=fetch):
    if args.force and not args.fetch:
        raise ValueError('--force requires --fetch')
    if args.pinned and (args.since or args.until):
        raise ValueError('--pinned is a bootstrap snapshot; omit it when selecting a time window')
    lock = loads(Path(args.lock).read_bytes())
    vendor = Path(args.vendor)
    state = Path(args.state)
    success_path = state / 'last-success.json'
    previous = loads(success_path.read_bytes()) if success_path.exists() else {}
    started = timestamp(datetime.now(timezone.utc))
    until_dt = timestamp(args.until) if args.until else timestamp(started)
    since_value = args.since or previous.get('until')
    since_dt = timestamp(since_value) if since_value else None
    if since_dt and since_dt > until_dt:
        raise ValueError('--since must not be later than --until')
    if until_dt > timestamp(started) + timedelta(seconds=5):
        raise ValueError('--until must not be in the future')
    window = {'since': timestamp(since_dt) if since_dt else None, 'until': timestamp(until_dt),
              'clock': 'upstream_commit_time_utc', 'semantics': 'snapshot_as_of_until_with_change_log'}
    sources = {k: dict(v) for k, v in lock['sources'].items()}
    if not args.fetch and previous.get('sources'):
        sources = {k: dict(v) for k, v in previous['sources'].items()}
    changes = {}
    raw = {}
    attempt = {'started_at': started, **window, 'previous_downloaded_at': previous.get('downloaded_at'),
               'mode': 'fetch' if args.fetch else 'offline'}
    try:
        if args.fetch and not args.pinned:
            for key, source in sources.items():
                latest = commits(source, window['until'])
                if not latest:
                    raise ValueError('No source snapshot exists before --until: ' + key)
                source['revision'] = latest[0]['revision']
                source['updated_at'] = latest[0]['updated_at']
                changes[key] = commits(source, window['until'], window['since']) if window['since'] else latest
        cache_path = state / 'cache-index.json'
        cache = loads(cache_path.read_bytes()) if cache_path.exists() else {}

        def read_one(spec):
            path = vendor / spec['local']
            source = sources[spec['source']]
            cached = cache.get(spec['local'], {})
            data = path.read_bytes() if path.exists() else None
            digest = hashlib.sha256(data).hexdigest() if data is not None else None
            pinned = source['revision'] == lock['sources'][spec['source']]['revision']
            expected = spec['sha256'] if pinned else cached.get('sha256')
            matching_revision = pinned or cached.get('revision') == source['revision']
            if data is not None and digest == expected and matching_revision and not args.force:
                return spec, data, 'cache'
            if not args.fetch:
                raise ValueError('Missing or invalid offline source: ' + spec['local'] + '; use --fetch --pinned once')
            url = 'https://raw.githubusercontent.com/' + source['repository'] + '/' + source['revision'] + '/' + spec['path']
            data = get(url)
            if pinned and hashlib.sha256(data).hexdigest() != spec['sha256']:
                raise ValueError('Pinned source digest mismatch: ' + spec['local'])
            if spec['path'].endswith('.json'):
                loads(data)
            return spec, data, 'download'

        entries = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for spec, data, origin in pool.map(read_one, lock['files']):
                raw[spec['local']] = data
                prior_file = cache.get(spec['local'], {})
                entries.append({'path': spec['local'], 'sha256': hashlib.sha256(data).hexdigest(),
                                'revision': sources[spec['source']]['revision'], 'origin': origin,
                                'downloaded_at': timestamp(datetime.now(timezone.utc)) if origin == 'download' else prior_file.get('downloaded_at'),
                                'previous_downloaded_at': prior_file.get('downloaded_at') if origin == 'download' else prior_file.get('previous_downloaded_at')})
        # Validate the complete candidate before replacing any installed data.
        fresh_download = any(e['origin'] == 'download' for e in entries)
        downloaded = timestamp(datetime.now(timezone.utc)) if fresh_download else previous.get('downloaded_at')
        prior_download = previous.get('downloaded_at') if fresh_download else previous.get('previous_downloaded_at')
        pack = normalize(raw, lock, sources, window, downloaded, prior_download)
        pack['synced_at'] = started
        payload = encoded(pack)
        if len(payload) > MAX_BYTES:
            raise ValueError('Runtime pack exceeds limit')
        output = Path(args.output)
        if output.exists():
            current = output.read_bytes()
            try:
                if loads(current).get('schema') == SCHEMA:
                    atomic(output.with_suffix('.previous.json'), current)
            except (ValueError, AttributeError):
                pass
        if args.fetch:
            for spec in lock['files']:
                atomic(vendor / spec['local'], raw[spec['local']])
            atomic(cache_path, encoded({e['path']: e for e in entries}))
            resolved = dict(lock, sources=sources)
            by_path = {e['path']: e for e in entries}
            resolved['files'] = [dict(s, sha256=by_path[s['local']]['sha256']) for s in lock['files']]
            # Freeze resolved revisions alongside sources for reproducible releases.
            atomic(vendor / 'sources.snapshot.json', encoded(resolved))
        atomic(output, payload)
        attempt.update({'finished_at': timestamp(datetime.now(timezone.utc)), 'status': 'success',
                        'downloaded_at': downloaded, 'previous_downloaded_at': prior_download,
                        'sources': sources, 'changes': changes,
                        'files': entries, 'coverage': pack['coverage'], 'pack_sha256': hashlib.sha256(payload).hexdigest()})
        if args.fetch:
            atomic(success_path, encoded(attempt))
        return pack, attempt
    except Exception as error:
        attempt.update({'finished_at': timestamp(datetime.now(timezone.utc)), 'status': 'failed', 'error': str(error)})
        raise
    finally:
        state.mkdir(parents=True, exist_ok=True)
        with (state / 'history.jsonl').open('ab') as stream:
            stream.write(encoded(attempt))


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--fetch', action='store_true', help='Allow HTTPS downloads; default is an offline rebuild')
    p.add_argument('--pinned', action='store_true', help='Fetch the published lock revisions rather than resolving --until')
    p.add_argument('--force', action='store_true', help='Download again even if a valid cached copy exists (requires --fetch)')
    p.add_argument('--since', help='ISO date/time (UTC when timezone is omitted); default: previous successful window end')
    p.add_argument('--until', help='ISO date/time; default: current UTC time')
    snapshot = ROOT / 'data/vendor/sources.snapshot.json'
    p.add_argument('--lock', default=str(snapshot if snapshot.exists() else ROOT / 'data/sources.lock.json'))
    p.add_argument('--vendor', default=str(ROOT / 'data/vendor'))
    p.add_argument('--state', default=str(ROOT / '.data-sync'))
    p.add_argument('--output', default=str(ROOT / 'reframework/data/FootworkCoach/knowledge_pack.json'))
    return p


def main():
    args = parser().parse_args()
    try:
        pack, report = execute(args)
    except Exception as error:
        raise SystemExit('Data refresh failed; installed runtime pack preserved: ' + str(error))
    print(json.dumps({'output': args.output, 'window': pack['window'], 'downloaded_at': pack['downloaded_at'],
                      'previous_downloaded_at': pack['previous_downloaded_at'], 'coverage': pack['coverage'],
                      'history': str(Path(args.state) / 'history.jsonl')}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
