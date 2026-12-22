"""Compare direct-normal training captures with a local CAPCOM Frame Data export.

    python3 -m tools.official_normal_check official-frames.json training.sqlite3 --out derived

The training database is read-only. A timing match identifies a consistency
check between two sources; the official page's game version is unverified,
and a strike rectangle does not establish contact, damage or policy safety.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
import io
import json
from pathlib import Path
import sqlite3

from .archive_io import digest, save
from .official_frames import _safe_cell
from .training_capture import MASKS
from .training_export import check_boxes


BUTTONS = {'classic': ('LP', 'MP', 'HP', 'LK', 'MK', 'HK'),
           'modern': ('L', 'M', 'H')}
COMMANDS = {
    style: dict(zip(MASKS[style], buttons + tuple('2+' + b for b in buttons)))
    for style, buttons in BUTTONS.items()
}
FIELDS = ('startup', 'active', 'recovery', 'hit_advantage', 'block_advantage')
NEUTRAL = ('FOOTWORK', 'STAND', 'SIT')
AIR = frozenset(('(During a jump)', '(During a neutral jump)',
                 '(During a forward jump)', '(During a backward jump)'))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def observe(db, trial, command):
    """Reconstruct first strike from the button edge, not engine action_frame."""
    press = trial['press_frames']
    require(type(press) is int and 0 < press < trial['frames'], 'invalid press length')
    claimed = trial['first_strike']
    require(claimed is None or type(claimed) is int and 0 < claimed <= trial['frames'],
            'invalid exported first strike')
    # Include release even for a fast move. A missing aggregate is checked
    # over the entire post-input trace.
    end = max(press, claimed-1) if claimed is not None else trial['frames']
    rows = list(db.execute(
        'SELECT * FROM frames WHERE sha=? AND tick BETWEEN -1 AND ? ORDER BY tick,slot',
        (trial['sha'], end)))
    require(rows and len(rows) % 2 == 0, 'missing frame pair')
    first = None
    first_pair = None
    prev = {}
    initial = {}
    slot = trial['slot']
    require(slot in (1, 2), 'invalid player slot')
    mask = trial['mask']
    identities = {slot: (trial['character'], trial['style']),
                  3-slot: (trial['opponent'], trial['opponent_style'])}
    onset = None
    for index in range(0, len(rows), 2):
        pair = rows[index:index+2]
        tick = index//2-1
        require(tuple(f['slot'] for f in pair) == (1, 2) and
                all(f['tick'] == tick for f in pair), 'missing or discontinuous tick')
        require(pair[0]['source'] == pair[1]['source'] and
                pair[0]['game_frame'] == pair[1]['game_frame'], 'frame clocks disagree')
        pair_strikes = {}
        for f in pair:
            s = f['slot']
            require((f['character'], f['style']) == identities[s] and f['paused'] == 0,
                    'fighter identity or pause changed')
            if tick == -1:
                initial[s] = f
                require(f['state'] in NEUTRAL and f['y'] == 0 and f['facing_right'] in (0, 1),
                        'input did not begin grounded in neutral')
            else:
                prior = prev[s]
                require(f['source'] == prior['source'] + 1 and
                        f['game_frame'] == prior['game_frame'] + 1 and
                        f['facing_right'] == initial[s]['facing_right'], 'clock or facing changed')
            expected = mask if s == slot and 0 <= tick < press else 0
            # These direct standing/down-only masks are identical when mirrored.
            require(f['input_relative'] == expected and f['input_absolute'] == expected,
                    'input readback differs from direct relative command')
            boxes = json.loads(f['boxes'])
            check_boxes(boxes)
            pair_strikes[s] = boxes['strike'] or []
            if s == slot and tick == 0:
                require(f['state'] == 'ATCK' and f['action_frame'] == 0 and
                        f['action_id'] == trial['onset_id'] and f['action_id'] != initial[s]['action_id'], 'no fresh attack action on input edge')
                onset = f
            prev[s] = f
        if first is None:
            actor_strikes = pair_strikes[slot]
            require(not pair_strikes[3-slot] and (tick >= 0 or not actor_strikes),
                    'pre-existing or opposing strike')
            if tick>=0:
                actor=pair[slot-1]
                require(actor['state']=='ATCK' and actor['action_frame']==tick and
                        actor['hitstun']==actor['blockstun']==0, 'interrupted attack startup')
            if actor_strikes:
                require(pair[0]['hitstop']==pair[1]['hitstop'] and pair[0]['hitstop']>=0,
                        'inconsistent freeze on first strike')
                # Freeze can begin on the very first active frame. It must
                # not have interrupted the clock before that frame.
                f = pair[slot-1]
                require(f['state'] == 'ATCK' and all(r['left'] < r['right'] and r['bottom'] < r['top']
                                                     for r in actor_strikes), 'invalid first attack rectangle')
                first, first_pair = f, pair
            else:
                require(all(f[k] == 0 for f in pair for k in ('hitstop', 'hitstun', 'blockstun')),
                        'intervening stun or freeze')
    require(rows[-1]['tick'] >= press, 'missing release frame')
    require(rows[-1]['tick'] >= min(end, trial['frames']-1) or claimed is None,
            'missing claimed first strike frame')
    require(onset is not None and first is not None, 'no observed first attack rectangle')
    require(first['tick']+1 == claimed, 'exported first strike differs from observed frames')
    return dict(status='ok', relative_command=command, onset_action_id=onset['action_id'],
                input_source_frame=onset['source'], input_game_frame=onset['game_frame'],
                first_strike=first['tick']+1, first_strike_tick=first['tick'],
                first_strike_source_frame=first['source'], first_strike_game_frame=first['game_frame'],
                first_strike_action_id=first['action_id'], first_strike_action_frame=first['action_frame'],
                first_strike_hitstop=[f['hitstop'] for f in first_pair],
                facing_right=bool(onset['facing_right']))


def _direct(group, command):
    """Match one simultaneous direction/button input, without reading a chain as its last button."""
    tokens = [(t['kind'], t['value']) for t in group['tokens'] if t['kind'] != 'text']
    parts = command.split('+')
    if len(parts) == 2:
        return tokens == [('direction', parts[0]), ('operator', '+'), ('button', parts[1])]
    return tokens in ([('button', command)],
                      [('direction', '5'), ('operator', '+'), ('button', command)])


def _reference(page, row, branch, conditions):
    return dict(name=row['name'], category=row['category'], row=row['row'], command=branch['command'],
                conditions=conditions, source_sha256=page['source_sha256'],
                source_file=page['source_file'], source_url=page['source_url'],
                startup=row.get('startup'), active=row['raw'].get('active'),
                active_segments=row.get('active_segments'), recovery=row.get('recovery'),
                hit_advantage=row.get('hit_advantage'), block_advantage=row.get('block_advantage'),
                damage=row.get('damage'), raw={k: row['raw'].get(k) for k in (*FIELDS, 'active_detail', 'damage')})


def match(page, rows, command, *, neutral):
    if page is None:
        return dict(status='official_page_missing', candidates=[])
    if command is None:
        return dict(status='unsupported_input', candidates=[])
    found = []
    for row in rows:
        if row['category'] != 'Normal Moves':
            continue
        branches = [('primary', row), ('alternate', row.get('alternate'))]
        for variant, branch in branches:
            if not branch or not _direct(branch, command):
                continue
            conditions = list(dict.fromkeys(row.get('conditions', []) + branch.get('conditions', []) +
                                             [t['value'] for t in branch['tokens'] if t['kind'] == 'text']))
            if neutral and any(condition == air or condition.startswith(air+' ')
                               for condition in conditions for air in AIR):
                continue
            ref = _reference(page, row, branch, conditions)
            ref.update(input_variant=variant, condition_unresolved=bool(conditions) or
                       variant != 'primary' or row.get('command_uncertain', False))
            found.append(ref)
    result = dict(candidates=found)
    if not found:
        return dict(status='official_move_missing', **result)
    if len(found) != 1:
        return dict(status='ambiguous_official_move', **result)
    candidate = found[0]
    if candidate['condition_unresolved'] or not neutral:
        return dict(status='official_condition_unresolved', **result)
    return dict(status='ok', official=candidate, **result)


def _index(official):
    require(official.get('schema') == 'footwork.official-frames.v1', 'unsupported official frame schema')
    pages, all_pages = {}, {}
    for page in official['pages']:
        key = page['character_id'], page['style']
        source = page['source_sha256']
        require(source not in all_pages and (key[0] is None or key not in pages),
                'duplicate official page')
        all_pages[source] = page
        if key[0] is not None:
            pages[key] = page
    rows = defaultdict(list)
    seen = set()
    for row in official['rows']:
        page = all_pages.get(row['source_sha256'])
        key = row['source_sha256'], row['row']
        require(page is not None and key not in seen and
                all(row[k] == page[k] for k in ('character_id', 'style', 'slug')),
                'official row disagrees with its source page')
        seen.add(key)
        rows[row['source_sha256']].append(row)
    require(all(len(rows[source]) == p['row_count'] for source, p in all_pages.items()),
            'official page row count differs')
    return pages, rows


def compare(official, database):
    pages, rows = _index(official)
    results = []
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        for t in db.execute('SELECT * FROM trials ORDER BY build,character,style,mask,slot,sha'):
            item = {k: t[k] for k in ('sha', 'file', 'build', 'character', 'style', 'slot',
                                      'opponent', 'opponent_style', 'mask', 'press_frames')}
            command = COMMANDS.get(t['style'], {}).get(t['mask'])
            if t['metadata'] and json.loads(t['metadata']).get('trial',{}).get('route'):
                command = None
            item['relative_command'] = command
            page = pages.get((t['character'], t['style']))
            observation = dict(status='unsupported_input')
            if command:
                try:
                    observation = observe(db, t, command)
                except (ValueError, TypeError, KeyError, IndexError) as exc:
                    observation = dict(status='invalid_observation', error=str(exc),
                                       exported_first_strike=t['first_strike'])
            mapping = match(page, rows[page['source_sha256']] if page else [], command,
                            neutral=observation['status']=='ok')
            status = observation['status'] if observation['status'] != 'ok' else mapping['status']
            delta = None
            if status == 'ok':
                startup = mapping['official']['startup']
                if type(startup) is int and startup > 0:
                    delta = observation['first_strike'] - startup
                    status = 'match' if delta == 0 else 'mismatch'
                else:
                    status = 'official_startup_unknown'
            item.update(status=status, startup_delta=delta, observation=observation, mapping=mapping)
            results.append(item)
    return dict(schema='footwork.official-normal-check.v1',
                official_game_build=official.get('game_build'),
                official_version_status=official.get('version_status'),
                timing_basis='first attack rectangle, input edge = frame 1',
                summary=dict(sorted(Counter(r['status'] for r in results).items())), trials=results)


def export(official_path, database, out):
    raw = Path(official_path).read_bytes()
    result = compare(json.loads(raw), database)
    result.update(official_file=str(Path(official_path).resolve()), official_sha256=digest(raw),
                  training_database=str(Path(database).resolve()))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    save(out/'official-normal-check.json', (json.dumps(result, ensure_ascii=False, indent=2)+'\n').encode())
    stream = io.StringIO()
    fields = ('sha', 'file', 'build', 'character', 'style', 'slot', 'opponent', 'opponent_style', 'mask',
              'relative_command', 'press_frames', 'status', 'startup_delta')
    observed = ('first_strike', 'onset_action_id', 'first_strike_action_id', 'first_strike_action_frame',
                'first_strike_source_frame', 'first_strike_hitstop')
    official = ('name', 'row', *FIELDS, 'damage', 'source_sha256', 'source_url')
    writer = csv.writer(stream)
    writer.writerow([*fields, 'observation_status', 'observation_error', *observed, 'mapping_status',
                     *('official_'+k for k in official), *('official_raw_'+k for k in FIELDS),
                     'candidate_rows'])
    for item in result['trials']:
        obs, mapping = item['observation'], item['mapping']
        ref = mapping.get('official', {})
        cells = [*(item[k] for k in fields), obs['status'], obs.get('error'),
                 *(obs.get(k) for k in observed), mapping['status'],
                 *(ref.get(k) for k in official), *(ref.get('raw', {}).get(k) for k in FIELDS),
                 json.dumps(mapping['candidates'], ensure_ascii=False)]
        writer.writerow(map(_safe_cell, cells))
    save(out/'official-normal-check.csv', stream.getvalue().encode('utf-8-sig'))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('official_frames', type=Path)
    parser.add_argument('training_database', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = export(args.official_frames, args.training_database, args.out)
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(trials=len(report['trials']), summary=report['summary']), ensure_ascii=False))


if __name__ == '__main__':
    main()
