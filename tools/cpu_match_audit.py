"""Audit local offline CPU captures from AAAMatchCapture.lua.

Native boundaries and per-frame readback, not inferred match outcomes from
advice or short clips. Undecoded flags remain raw observations.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import json
import math
from pathlib import Path
import re
import zlib

if __package__:
    from .archive_io import digest, encode, save
else:
    from archive_io import digest, encode, save


BUILD = 'steam-build:26450656'
NAME = re.compile(r'match-(\d+)-(\d+)\.json(?:\.gz)?$')
ATTACK = {'ATCK', 'SPECIAL', 'SUPER'}
STYLE = {0: 'classic', 1: 'modern'}
BUTTON_ENTRY = {16: 16, 32: 32, 512: 64, 64: 128, 128: 256, 2048: 512}
CALIBRATION_NAMES = {'modern': 'input-mapping.json', 'classic': 'input-mapping-classic.json'}
OFFSETS = range(6)


def integer(value):
    return type(value) is int


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def rows(value):
    # REFramework's JSON encoder may serialize an empty Lua array as {}.
    if value is None or value == {}:
        return []
    require(isinstance(value, list), 'expected capture array')
    return value


def identity_check(identity):
    require(identity['mode'] in (3,4) and identity['side'] in (1, 2), 'not offline CPU match identity')
    player, cpu = identity['player'], identity['cpu']
    require(player['ctrl'] == 0 and cpu['ctrl'] == 2, 'not one local player against CPU')
    require(all(integer(v) for v in (player['id'], cpu['id'], cpu['level'])) and cpu['level']==7,
            'unknown fighter or native CPU level outside capture protocol')
    require(player['style'] in STYLE and cpu['style'] in STYLE, 'unknown native control style')




def entry_mask(mask, style):
    if not integer(mask) or mask < 0:
        return None
    direction, buttons = mask % 16, mask - mask % 16
    # Both DI entry combinations were measured as dedicated contextual masks.
    if style == 'modern' and buttons == 256:
        return direction + 4096
    if style == 'classic' and buttons == 2560:
        return direction + 576
    if buttons & ~sum(BUTTON_ENTRY):
        return None
    return direction + sum(native for entry, native in BUTTON_ENTRY.items() if buttons & entry)


def calibration(directory):
    reports = {}
    for style, name in CALIBRATION_NAMES.items():
        path = directory/name
        if not path.is_file():
            continue
        raw = path.read_bytes()
        data = json.loads(raw)
        require(data['match'] == f'32:{style}:10:classic:{BUILD}', 'input calibration matchup differs')
        timeline = {r['source']: r for r in data['rows']}
        ticks = list(timeline)
        require(len(ticks)==len(data['rows']) and all(b==a+1 for a,b in zip(ticks,ticks[1:])),
                'input calibration source continuity differs')
        require(any(entry_mask(r.get('array_mask'),style) not in (None,0) for r in data['rows']),
                'input calibration lacks converted input')
        stats = {}
        for offset in OFFSETS:
            count = wrong = 0
            for source, row in timeline.items():
                expect = entry_mask(row.get('array_mask'), style)
                later = timeline.get(source+offset)
                if expect is not None and later and integer(later.get('absolute')):
                    count += 1
                    wrong += expect != later['absolute']
            stats[str(offset)] = dict(compared=count, mismatches=wrong)
        exact = [int(k) for k,v in stats.items() if v['compared'] and not v['mismatches']]
        require(path.read_bytes()==raw, 'input calibration changed while reading')
        reports[style] = dict(file=str(path.resolve()), sha256=digest(raw), offsets=stats,
                              exact_training_offset=exact[0] if len(exact)==1 else None)
    return reports


def expected_absolute(mask, facing):
    if type(facing) is not bool:
        return None
    if not facing:
        return mask
    # Relative 4 = forward, interpreted by the native facing at emission.
    return (mask & ~12) + (8 if mask & 4 else 0) + (4 if mask & 8 else 0)


def location(row):
    return row['_loc']


def adjacent(a, b):
    return a['round'] == b['round'] and b['source'] == a['source'] + 1


def player_check(row, identity):
    side = identity['side']
    ps = row['players']
    require(isinstance(ps, list) and len(ps) == 2, 'missing battle players')
    for player, spec in ((ps[side - 1], identity['player']), (ps[2 - side], identity['cpu'])):
        require(player['character'] == spec['id'] and player['style'] == STYLE[spec['style']], 'fighter identity changed')
    require(integer(row['source']) and integer(row['round']) and row['round'] >= 0, 'missing native round clock')


def load_capture(root, paths):
    chunks, collections, sources = [], defaultdict(list), []
    identity = None
    command = None
    run_id = None
    manifest_path = None
    manifest = None
    manifest_raw = None
    by_chunk={}
    for path in sorted(paths, key=lambda p: (int(NAME.fullmatch(p.name)[2]),p.suffix!='.gz',str(p))):
        container = path.read_bytes()
        raw = gzip.decompress(container) if path.suffix=='.gz' else container
        data = json.loads(raw)
        name = NAME.fullmatch(path.name)
        i, chunk = name[1], int(name[2])
        require(str(data['id']) == i and data['chunk'] == chunk and data['build'] == BUILD, 'chunk identity mismatch')
        identity_check(data['identity'])
        if identity is None:
            run_id, identity, command = i, data['identity'], data.get('command')
        require(i == run_id and data['identity'] == identity and data.get('command') == command, 'capture identity changed')
        if command is not None:
            require(command['side'] == identity['side'] and command['character'] == identity['player']['id']
                    and command['opponent'] == identity['cpu']['id'] and command['native_cpu_level'] == identity['cpu']['level']
                    and command['cpu_menu_level'] == 8 and str(command.get('id',i))==i, 'capture command and CPU descriptor differ')
        file = str(path.relative_to(root))
        native_name=path.name.removesuffix('.gz')
        candidate=path.parent/f'match-sha256-{i}.json'
        if path.suffix=='.gz' or candidate.is_file():
            if manifest_path is None:
                manifest_path=candidate
                manifest_raw=candidate.read_bytes()
                manifest=json.loads(manifest_raw)
                require(isinstance(manifest,dict), 'invalid native checksum manifest')
            require(candidate==manifest_path and manifest.get(native_name)==digest(raw), 'native capture checksum differs')
        source=dict(file=file,native_file=native_name,sha256=digest(raw),bytes=len(raw),chunk=chunk,
                    container_sha256=digest(container),duplicate_copies=[])
        if chunk in by_chunk:
            original=by_chunk[chunk]
            require(original['sha256']==source['sha256'], 'conflicting duplicate capture chunk')
            require(path.read_bytes()==container, 'duplicate capture changed while reading')
            original['duplicate_copies'].append(dict(file=file,container_sha256=source['container_sha256']))
            continue
        chunks.append(chunk)
        by_chunk[chunk]=source
        sources.append(source)
        for kind in ('samples', 'frames', 'boundaries'):
            for j, row in enumerate(rows(data[kind])):
                require(isinstance(row, dict), 'bad capture row')
                if kind != 'boundaries':
                    player_check(row, identity)
                else:
                    require(integer(row['source']) and integer(row['round']), 'missing boundary clock')
                    rule=row.get('rule')
                    require(isinstance(rule,dict) and rule.get('GameMode')==identity['mode'], 'boundary rule mode differs')
                if kind == 'frames':
                    native = row['native']
                    require(native['round'] == row['round'] and native['source'] == row['source']
                            and native['fight_st'] == 4 and native['is_fight_end'] is False, 'frame native anchor differs')
                elif kind == 'samples':
                    context = row['context']
                    require(context['mode'] == identity['mode'] and context['side'] == identity['side']
                            and context['character'] == identity['player']['id'] and context['opponent'] == identity['cpu']['id']
                            and context['network_checked'] is True and context['network_battle'] is False
                            and context.get('cpu_level',identity['cpu']['level'])==identity['cpu']['level']
                            and context.get('style',STYLE[identity['player']['style']])==STYLE[identity['player']['style']],
                            'sample lost offline CPU binding')
                row['_loc'] = dict(file=file, chunk=chunk, collection=kind, index=j,
                                   source=row['source'], round=row['round'])
                collections[kind].append(row)
        require(path.read_bytes() == container, 'capture changed while reading')
    require(chunks == sorted(set(chunks)), 'duplicate capture chunks')
    missing = sorted(set(range(1, chunks[-1] + 1)) - set(chunks))
    native_manifest=None
    if manifest_path is not None:
        require(manifest_path.read_bytes()==manifest_raw, 'native checksum manifest changed')
        require(set(manifest)=={r['native_file'] for r in sources}, 'native checksum manifest chunk set differs')
        require(all(manifest[r['native_file']]==r['sha256'] for r in sources), 'native capture checksum differs')
        native_manifest=dict(file=str(manifest_path.relative_to(root)),sha256=digest(manifest_raw))
    return run_id, identity, command, dict(collections), sources, missing, native_manifest


def contact(now, old):
    hit = number(now.get('hitstun')) and number(old.get('hitstun')) and now['hitstun'] > old['hitstun']
    block = number(now.get('blockstun')) and number(old.get('blockstun')) and now['blockstun'] > old['blockstun']
    loss = old['hp'] - now['hp'] if number(now.get('hp')) and number(old.get('hp')) else None
    if hit and not block and now.get('blockstun') == 0:
        return 'hit', loss
    if block and not hit and now.get('hitstun') == 0:
        return 'block', loss
    if hit or block or (loss is not None and loss > 0):
        return 'damage_unknown', loss
    return None, loss


def compact_player(p):
    return {k: p[k] for k in ('character', 'style', 'x', 'y', 'hp', 'drive', 'super', 'state_name',
            'action_id', 'action_frame', 'hitstun', 'blockstun', 'hitstop', 'input_relative', 'qa_flags') if k in p}


def compact(row):
    return dict(location=location(row), players=[compact_player(p) for p in row['players']])


def decision_rows(samples):
    indexed, duplicates = {}, []
    for row in samples:
        key = row['round'], row['source']
        decision = row.get('decision')
        if decision is not None:
            require(integer(decision['relative_mask']) and 0 <= decision['relative_mask'] <= 65535
                    and isinstance(decision['topic'], str) and isinstance(decision['command'], str), 'invalid decision')
        if key in indexed:
            duplicates.append(dict(first=location(indexed[key]), duplicate=location(row)))
            continue
        indexed[key] = row
    return indexed, duplicates


def excerpt(frames, index, sample_index, radius=6):
    target = frames[index]
    same = [r for r in frames[max(0, index-radius):index+radius+1]
            if r['round'] == target['round'] and abs(r['source']-target['source']) <= radius]
    decisions = [dict(location=location(s), decision=s['decision']) for s in
                 (sample_index.get((target['round'], src)) for src in range(target['source']-radius, target['source']+radius+1))
                 if s and s.get('decision')]
    return dict(before=compact(same[0]), at=compact(target), after=compact(same[-1]), decisions=decisions)


def analyze_frames(frames, samples, side, training_offset=None):
    own, other = side-1, 2-side
    index, duplicate_samples = decision_rows(samples)
    clocks = {}
    action_starts, contacts, failures, gaps, duplicates = [], [], [], [], []
    decision_frames = Counter()
    readbacks = Counter()
    offset_stats = {str(o): Counter() for o in OFFSETS}
    unmatched_examples, unmatched_signatures = [], set()
    recommendations = []
    action_state_coverage = Counter()
    qa_flag_values = defaultdict(Counter)
    previous_episode = None
    for row in samples:
        decision = row.get('decision')
        if not decision:
            previous_episode = None
            continue
        topic = decision['topic']
        decision_frames[topic] += 1
        signature = (topic, decision['command'])
        if previous_episode and adjacent(previous_episode['_last'], row) and previous_episode['signature'] == signature:
            previous_episode['end'] = location(row)
            previous_episode['_last'] = row
        else:
            previous_episode = dict(signature=signature, start=location(row), end=location(row), _last=row)
            recommendations.append(previous_episode)
    for r in recommendations:
        del r['_last']
    for i, row in enumerate(frames):
        key = row['round'], row['source']
        if key in clocks:
            duplicates.append(dict(first=location(clocks[key]), duplicate=location(row)))
        else:
            clocks[key] = row
        for j, p in enumerate(row['players'], 1):
            if isinstance(p.get('state_name'), str) and integer(p.get('action_id')):
                action_state_coverage[str(j)] += 1
            for flag, value in (p.get('qa_flags') or {}).items():
                qa_flag_values[f'{j}:{flag}'][str(value)] += 1
        old = frames[i-1] if i else None
        if old and old['round'] == row['round'] and not adjacent(old, row):
            gaps.append(dict(before=location(old), after=location(row), delta=row['source']-old['source']))
        if not old or not adjacent(old, row):
            continue
        for j, (p, q) in enumerate(zip(row['players'], old['players']), 1):
            if p.get('state_name') in ATTACK and (p.get('action_id') != q.get('action_id')
                    or q.get('state_name') not in ATTACK or (number(p.get('action_frame'))
                    and number(q.get('action_frame')) and p['action_frame'] < q['action_frame'])):
                action_starts.append(dict(side=j, action=p.get('action_id'), state=p.get('state_name'),
                                          action_frame=p.get('action_frame'), location=location(row)))
            kind, loss = contact(p, q)
            if kind:
                event = dict(target=j, kind=kind, hp_loss=loss, location=location(row),
                             before=location(old), airborne_before=bool(number(q.get('y')) and q['y'] > .08),
                             observed_flags=p.get('qa_flags'))
                contacts.append(event)
                if j == side and (kind=='hit' or loss is not None and loss>0):
                    failures.append(dict(event=event, **excerpt(frames, i, index)))
    for key, s in index.items():
        decision = s.get('decision')
        if decision is None or key not in clocks:
            continue
        expect = expected_absolute(decision['relative_mask'], s['players'][own].get('facing_right'))
        previous = index.get((key[0], key[1]-1))
        prior = previous.get('decision') if previous else None
        prior_absolute = expected_absolute(prior['relative_mask'], previous['players'][own].get('facing_right')) if prior else None
        transition = prior_absolute is not None and expect is not None and expect != prior_absolute
        nearby = []
        unmatched = None
        for offset in OFFSETS:
            native = clocks.get((key[0], key[1]+offset))
            actual = native['players'][own].get('input_absolute') if native is not None else None
            comparable = expect is not None and integer(actual)
            stat = offset_stats[str(offset)]
            if comparable:
                stat['compared'] += 1
                stat['matched'] += expect == actual
                if transition:
                    stat['transition_compared'] += 1
                    stat['transition_matched'] += expect == actual
            if native:
                nearby.append(dict(offset=offset, location=location(native), observed_absolute=actual,
                                   observed_relative=native['players'][own].get('input_relative')))
            if offset != training_offset:
                continue
            if not comparable:
                readbacks['unknown'] += 1
            elif actual == expect:
                readbacks['mask_seen_at_training_offset'] += 1
            else:
                readbacks['mask_unmatched_at_training_offset'] += 1
                signature = decision['topic'], decision['command'], expect, actual
                if signature not in unmatched_signatures and len(unmatched_examples)<128:
                    unmatched_signatures.add(signature)
                    unmatched = dict(decision=decision, expected_absolute=expect,
                        sample=location(s), training_offset=training_offset)
        if unmatched:
            unmatched_examples.append(dict(**unmatched, native=nearby))
        if training_offset is None:
            readbacks['unknown'] += 1
    scored = [(v['transition_matched']/v['transition_compared'], int(k)) for k,v in offset_stats.items()
              if v['transition_compared']]
    best = [o for rate,o in scored if rate==max(r for r,_ in scored)] if scored else []
    coverage = sum((r['round'], r['source']) in index or (r['round'], r['source']-1) in index for r in frames)
    missing_decisions=[location(r) for r in frames if not index.get((r['round'],r['source']),{}).get('decision')]
    orphan_samples=[location(s) for key,s in index.items() if key not in clocks]
    valid_decisions_by_round=Counter(key[0] for key,s in index.items() if key in clocks and s.get('decision'))
    counters = Counter(f'{r["target"]}:{r["kind"]}' for r in contacts)
    counts = Counter(str(r['side']) for r in action_starts)
    # No verified native anti-air, punish, combo or recommendation-error
    # decoder in this capture. Airborne contacts and raw flags remain available.
    return dict(frames=len(frames), samples=len(samples), native_frames_with_same_or_previous_sample=coverage,
                native_frames_with_exact_decision=len(frames)-len(missing_decisions), missing_native_decision_locations=missing_decisions,
                source_gaps=gaps, duplicate_native_frames=duplicates, duplicate_samples=duplicate_samples,
                orphan_samples=orphan_samples, valid_decisions_by_round=valid_decisions_by_round,
                decision_frames=decision_frames, recommendation_episodes=recommendations, input_readback=readbacks, input_offset_stats=offset_stats,
                training_offset=training_offset, best_observed_transition_offsets=best,
                unmatched_input_examples=unmatched_examples,
                observed_attack_action_starts=counts, action_state_known_frames=action_state_coverage,
                raw_flag_values=qa_flag_values, action_starts=action_starts, contact_counts=counters,
                contacts=contacts, observed_airborne_target_hits=sum(r['target'] == other+1 and r['kind']=='hit'
                    and r['airborne_before'] for r in contacts),
                confirmed_anti_air=None, confirmed_punish=None, confirmed_combo=None,
                confirmed_false_recommendation=None, loss_excerpts=failures)


def frame_span(rows):
    if not rows:
        return None
    return dict(first=location(rows[0]), last=location(rows[-1]), frames=len(rows))


def active(boundary):
    return boundary.get('fight_st') == 4 and boundary.get('is_fight_end') is False


def team_wins(boundary):
    teams=boundary.get('teams')
    if not isinstance(teams,list) or len(teams)!=2:
        return None
    scores=[t.get('mWinCount') for t in teams]
    return scores if all(integer(n) and n>=0 for n in scores) else None


def win_target(boundary, identity):
    # In the captured 26450656 mode-3 rule, the visually confirmed three-round
    # menu is native RoundNum=3 (first to two round wins). Other rule encodings
    # remain unresolved until checked.
    rule=boundary.get('rule') or {}
    return 2 if rule.get('RoundNum')==3 and rule.get('GameMode')==identity['mode'] else None


def end_of_round(boundary):
    return boundary.get('fight_st') in (5,6,7)


def round_review(frames, boundary_rows, next_boundaries, identity):
    side = identity['side']
    first, last = frames[0], frames[-1]
    first_active = next((b for b in boundary_rows if active(b)), None)
    started_at = first_active if first_active and first_active['source']==first['source'] else None
    before = (boundary_rows[:boundary_rows.index(started_at)] if started_at else [])
    initial_hp = [p.get('hp') for p in first['players']]
    known_equal_hp = identity['player']['id']==32 and identity['cpu']['id']==10 and initial_hp==[10000,10000]
    initial_clock = (started_at and started_at.get('timer') == 99 and started_at.get('timer_ms') in (59,60)
                     and known_equal_hp)
    start = bool(started_at and (any(b['fight_st'] in (0,1,2,3) and b['source']<=started_at['source'] for b in before) or initial_clock))
    terminal = next((b for b in boundary_rows if end_of_round(b) and b['source']==last['source']), None)
    start = start and (terminal is None or boundary_rows.index(started_at)<boundary_rows.index(terminal))
    contiguous = all(adjacent(a,b) for a,b in zip(frames, frames[1:]))
    hp = [p.get('hp') for p in last['players']]
    if terminal and isinstance(terminal.get('hp'), list) and len(terminal['hp']) == 2:
        hp = terminal['hp']
    elif terminal and isinstance(terminal.get('players'), list) and len(terminal['players']) == 2:
        hp = [p.get('hp') for p in terminal['players']]
    hp_winner, hp_evidence, hp_draw = None, None, False
    if terminal and all(number(v) for v in hp):
        if hp[0] == 0 and hp[1] > 0 or hp[1] == 0 and hp[0] > 0:
            hp_winner = 1 if hp[0] > hp[1] else 2
            hp_evidence = dict(kind='terminal_ko_hp', hp=hp, boundary=location(terminal), frame=location(last))
        elif terminal.get('timer') == 0 and known_equal_hp and hp[0] != hp[1]:
            hp_winner = 1 if hp[0] > hp[1] else 2
            hp_evidence = dict(kind='terminal_timeout_hp', hp=hp, boundary=location(terminal), frame=location(last))
        elif hp==[0,0] or terminal.get('timer')==0 and known_equal_hp and hp[0]==hp[1]:
            hp_draw=True
            hp_evidence=dict(kind='terminal_tied_hp', hp=hp, boundary=location(terminal), frame=location(last))
    winner, evidence, final_score, score_valid, draw = None, None, None, False, False
    initial_score = team_wins(first_active) if first_active else None
    if initial_score is not None and terminal:
        after = [b for b in boundary_rows[boundary_rows.index(terminal):] if end_of_round(b)]
        # A score may first be committed at the next round's init. Never read
        # beyond that next round's first active boundary.
        for b in next_boundaries:
            after.append(b)
            if active(b):
                break
        scores = [(b,team_wins(b)) for b in after if team_wins(b) is not None]
        score_changes = [(i,b,score) for i,(b,score) in enumerate(scores) if score!=initial_score]
        if score_changes:
            changed_at, score_boundary, final_score=score_changes[0]
            delta=[b-a for a,b in zip(initial_score,final_score)]
            stable=all(score==final_score for _,score in scores[changed_at:])
            if stable and delta in ([1,0],[0,1],[1,1]):
                winner=1 if delta==[1,0] else 2 if delta==[0,1] else None
                draw=delta==[1,1] and hp_draw
                score_valid=(draw or (winner is not None and not hp_draw and (hp_winner is None or hp_winner==winner)))
                evidence=dict(kind='native_team_mWinCount_increment', initial=initial_score, final=final_score,
                              score_start=location(first_active), score_end=location(score_boundary),
                              hp_crosscheck=hp_evidence,
                              hp_crosscheck_agrees=score_valid if hp_evidence else None)
                if not score_valid:
                    winner=None
    return dict(round=first['round'], span=frame_span(frames),
                start_observed=start, terminal_observed=bool(terminal), contiguous=contiguous,
                complete=start and bool(terminal) and contiguous, winner=winner,
                result='win' if winner == side else 'loss' if winner is not None else 'draw' if draw else None,
                initial_score=initial_score, final_score=final_score, score_valid=score_valid, winner_evidence=evidence,
                terminal_hp_evidence=hp_evidence, start_boundary=location(started_at) if started_at else None,
                end_boundary=location(terminal) if terminal else None)


def match_terminal(boundary, identity):
    enum=boundary.get('fight_state_enum') or {}
    if any(enum.get(k)!=v for k,v in {'NOW':4,'WIN_WAIT':5,'WIN':6,'FINISH':7}.items()):
        return False
    scores,target=team_wins(boundary),win_target(boundary,identity)
    return (boundary.get('fight_st')==enum['FINISH'] and scores is not None and target is not None
            and max(scores)==target)


def source_rewinds(prior, now):
    # The character intro at source 1 resets to 0 at READY, before play.
    intro_reset = ((prior['fight_st'],prior['source'],now['fight_st'],now['source']) == (2,1,3,0)
                   and prior.get('timer') == now.get('timer') == 99
                   and team_wins(prior) is not None and team_wins(prior) == team_wins(now))
    return now['source'] < prior['source'] and not intro_reset


def prior_result_prefix(boundaries, frames, samples, identity):
    """Locate only a previous result screen preceding an evidenced fresh match."""
    if not frames or not boundaries or not match_terminal(boundaries[0],identity):
        return []
    initial_result = boundaries[0]
    prefix = []
    for boundary in boundaries:
        if not match_terminal(boundary,identity):
            break
        if (boundary['round'],boundary['source'],team_wins(boundary)) != (
                initial_result['round'],initial_result['source'],team_wins(initial_result)):
            return []
        prefix.append(boundary)
    if len(prefix) == len(boundaries) or initial_result['source'] <= 0:
        return []
    init = boundaries[len(prefix)]
    enum = init.get('fight_state_enum') or {}
    if (enum.get('ROUND_INIT') != 1 or init.get('fight_st') != 1 or init.get('is_fight_end') is not False
            or init['round'] != 0 or init['source'] != 0 or team_wins(init) != [0,0]
            or init.get('timer') != 99 or init.get('timer_ms') not in (59,60)):
        return []
    # The terminal and the reset must be distinct, ordered native captures.
    # A frame or decision in the preceding chunks could belong to a match
    # already in progress. Such evidence cannot be discarded as a result screen.
    init_chunk = location(init)['chunk']
    if (location(prefix[-1])['chunk'] >= init_chunk
            or not all(number(b.get('time')) and number(init.get('time')) and b['time'] <= init['time'] for b in prefix)
            or any(location(r)['chunk'] < init_chunk for collection in (frames,samples) for r in collection)):
        return []
    first_active = next((i for i,b in enumerate(boundaries[len(prefix):],len(prefix)) if active(b)),None)
    if first_active is None:
        return []
    opening = boundaries[len(prefix):first_active+1]
    active_boundary = opening[-1]
    if ((frames[0]['round'],frames[0]['source']) != (0,active_boundary['source'])
            or active_boundary.get('timer') != 99 or active_boundary.get('timer_ms') not in (59,60)
            or any(b['round'] != 0 or team_wins(b) != [0,0] or b['fight_st'] not in (0,1,2,3) for b in opening[:-1])
            or active_boundary['round'] != 0 or team_wins(active_boundary) != [0,0]
            or any(source_rewinds(a,b) for a,b in zip(opening,opening[1:]))
            or any(location(r)['chunk'] < location(active_boundary)['chunk'] for collection in (frames,samples) for r in collection)
            or samples and samples[0]['round']==0 and samples[0]['source'] < frames[0]['source']):
        return []
    return prefix


def capture_status(root, run_id, identity, command, sources, frames, samples):
    candidates = []
    for path in root.rglob('*match-status*.json'):
        raw = path.read_bytes()
        status = json.loads(raw)
        if str(status.get('id')) == run_id:
            candidates.append((path, raw, status))
    if not candidates:
        return None
    path, raw, status = max(candidates, key=lambda item: (item[2].get('stop_time') or 0, item[2].get('time') or 0))
    expected = [r['native_file'] for r in sources]
    consistent = (status.get('paths') == expected and status.get('identity') == identity
                  and status.get('command') == command and status.get('frames') == len(frames)
                  and status.get('samples') == len(samples) and path.read_bytes() == raw)
    return dict(file=str(path.relative_to(root)), sha256=digest(raw), consistent=consistent,
                closed=status.get('state') == 'idle' and number(status.get('stop_time')), status=status)


def analyze_capture(root, paths, calibration_reports):
    run_id, identity, command, data, sources, missing, native_manifest = load_capture(root, paths)
    frames, samples, boundaries = (data.get(k, []) for k in ('frames', 'samples', 'boundaries'))
    status = capture_status(root, run_id, identity, command, sources, frames, samples)
    prior_result = prior_result_prefix(boundaries, frames, samples, identity)
    match_boundaries = boundaries[len(prior_result):]
    by_round, boundary_by_round = defaultdict(list), defaultdict(list)
    for f in frames:
        by_round[f['round']].append(f)
    for b in match_boundaries:
        boundary_by_round[b['round']].append(b)
    round_results = [round_review(f, boundary_by_round[r], boundary_by_round[r+1], identity) for r, f in by_round.items()]
    training = calibration_reports.get(STYLE[identity['player']['style']], {}).get('exact_training_offset')
    analysis = analyze_frames(frames, samples, identity['side'], training)
    regression = any(b['round']<a['round'] for collection in (frames,match_boundaries)
                     for a,b in zip(collection,collection[1:]))
    # A result page may precede the reset, but its wall clock still
    # belongs to the capture. Source counters reset only between rounds.
    times = [b['time'] for b in boundaries if number(b.get('time'))]
    if any(now < prior for prior,now in zip(times,times[1:])):
        regression = True
    for group in boundary_by_round.values():
        for prior,now in zip(group,group[1:]):
            if (source_rewinds(prior,now)
                    or prior['fight_st'] >= 4 and now['fight_st'] < 4
                    or end_of_round(prior) and active(now)):
                regression = True
    terminal = next((b for b in reversed(match_boundaries) if match_terminal(b,identity) and frames
                     and b['round']==frames[-1]['round'] and b['source']>=frames[-1]['source']), None)
    if terminal and any(active(b) for b in match_boundaries[match_boundaries.index(terminal)+1:]):
        terminal = None
    reasons = []
    if missing: reasons.append('missing_chunks')
    if not status or not status['consistent'] or not status['closed']: reasons.append('capture_status_incomplete_or_mismatched')
    if command is None: reasons.append('CPU_command_binding_missing')
    if regression: reasons.append('round_regression_or_multiple_matches')
    if not round_results or list(by_round)!=list(range(len(by_round))): reasons.append('round_sequence_incomplete')
    if not round_results or not all(r['complete'] for r in round_results): reasons.append('round_boundaries_or_frames_incomplete')
    if not terminal: reasons.append('native_match_end_unconfirmed')
    if status and status['status'].get('error'):
        # A stop caused by leaving the completed result screen is acceptable
        # only with an already-recorded terminal and a closed, exact receipt.
        stopped=status['status'].get('stop_time')
        terminal_time=terminal.get('time') if terminal else None
        after_terminal=(terminal is not None and number(stopped) and number(terminal_time)
                        and stopped>=terminal_time and terminal is boundaries[-1]
                        and status['consistent'] and status['closed'])
        status['error_after_recorded_terminal']=bool(after_terminal)
        if not after_terminal: reasons.append('capture_error_before_verified_terminal')
    if analysis['duplicate_native_frames']: reasons.append('duplicate_native_frames')
    raw_native_capture_complete=not reasons
    automation_reasons=[]
    receipt=status['status'] if status else {}
    if (not frames or not status or not status['consistent'] or not number(receipt.get('start_time'))
            or (receipt.get('start_round'),receipt.get('start_source'))!=(frames[0]['round'],frames[0]['source'])):
        automation_reasons.append('automation_start_not_bound_to_first_native_frame')
    if not round_results or any(not analysis['valid_decisions_by_round'][r['round']] for r in round_results):
        automation_reasons.append('native_round_without_aligned_decision')
    if analysis['duplicate_samples']: automation_reasons.append('duplicate_samples')
    if analysis['orphan_samples']: automation_reasons.append('samples_without_exact_native_frame')
    automation_observed=not automation_reasons
    automation_sample_coverage_complete=(automation_observed and analysis['native_frames_with_exact_decision']==len(frames))
    winner, match_evidence = None, None
    expected_score=[0,0]
    counts_consistent=bool(round_results)
    for review in round_results:
        if (not review['score_valid'] or review['initial_score']!=expected_score or max(expected_score)>=2):
            counts_consistent=False
            break
        expected_score=review['final_score']
    if terminal:
        score=team_wins(terminal)
        counts_consistent=counts_consistent and expected_score==score
        match_evidence=dict(kind='native_FINISH_and_team_mWinCount', score=score, target=win_target(terminal,identity),
                            round_wins_consistent=counts_consistent, boundary=location(terminal))
        if raw_native_capture_complete and counts_consistent and score[0]!=score[1]:
            winner=1 if score[0]>score[1] else 2
    if not counts_consistent: reasons.append('round_score_chain_unknown_or_conflicting')
    completed=not reasons
    result='win' if winner==identity['side'] else 'loss' if winner is not None else 'draw' if completed and terminal and score[0]==score[1] else None
    return dict(id=run_id, identity=identity, capture_command=command, sources=sources, missing_chunks=missing, native_checksum_manifest=native_manifest,
                complete_match=completed, raw_native_capture_complete=raw_native_capture_complete,
                automation_observed=automation_observed, automation_reasons=automation_reasons,
                automation_sample_coverage_complete=automation_sample_coverage_complete, partial_reasons=reasons, rounds=round_results, capture_status=status,
                result=result,
                winner=winner, terminal=location(terminal) if terminal else None, winner_evidence=match_evidence,
                excluded_prior_result_markers=[location(b) for b in prior_result], boundaries=boundaries, **analysis)


def run(directory, calibration_directory=None, level_evidence=None, menu_native_level=None):
    if calibration_directory is None:
        calibration_directory = directory if (directory/'input-mapping.json').is_file() else directory.parent
    calibration_reports = calibration(calibration_directory)
    require((level_evidence is None)==(menu_native_level is None), 'menu level image and native mapping must be provided together')
    level_binding = None
    if level_evidence is not None:
        require(menu_native_level==7, 'native level must match the observed build mapping')
        raw = level_evidence.read_bytes()
        level_binding = dict(file=str(level_evidence.resolve()), sha256=digest(raw), cpu_menu_level=8,
                             native_cpu_level=menu_native_level, basis='supplied visually inspected menu-level evidence')
    groups = defaultdict(list)
    for path in directory.rglob('match-*.json*'):
        match = NAME.fullmatch(path.name)
        if match:
            groups[match[1]].append(path)
    captures, rejected, unstarted = [], [], []
    status_only = {}
    for path in directory.rglob('*match-status*.json'):
        raw = path.read_bytes()
        status = json.loads(raw)
        ident = str(status.get('id'))
        if not ident.isdecimal() or ident in groups:
            continue
        prev = status_only.get(ident)
        if not prev or (status.get('time') or 0) >= (prev['status'].get('time') or 0):
            status_only[ident] = dict(file=str(path.relative_to(directory)), sha256=digest(raw), status=status)
    for ident, item in status_only.items():
        status=item['status']
        if status.get('frames')==0 and status.get('samples')==0 and not status.get('paths'):
            unstarted.append(dict(id=ident, **item))
        else:
            rejected.append(dict(id=ident, reason='capture status without chunks', **item))
    for ident, paths in sorted(groups.items()):
        try:
            captures.append(analyze_capture(directory, paths, calibration_reports))
        except (ValueError, KeyError, TypeError, IndexError, OSError, EOFError, zlib.error) as e:
            rejected.append(dict(id=ident, files=[str(p.relative_to(directory)) for p in paths], reason=str(e)))
    def summaries(matches):
        complete = [r for r in matches if r['complete_match']]
        automated=[r for r in complete if r['automation_observed']]
        results = Counter(r['result'] for r in automated if r['result'] is not None)
        decided = results['win'] + results['loss']
        return dict(complete_matches=len(complete), partial_captures=len(matches)-len(complete),
                    automated_complete_matches=len(automated), strict_full_decision_coverage_matches=sum(r['automation_sample_coverage_complete'] for r in automated),
                    wins=results['win'], losses=results['loss'], draws=results['draw'], unknown_complete_results=len(automated)-decided-results['draw'],
                    win_rate=results['win']/decided if decided else None, win_rate_denominator=decided)
    matchups = defaultdict(list)
    for capture in captures:
        player, cpu = capture['identity']['player'], capture['identity']['cpu']
        key = (player['id'], STYLE[player['style']], cpu['id'], STYLE[cpu['style']], cpu['level'], capture['identity']['side'], capture['identity']['mode'])
        matchups[key].append(capture)
    by_matchup = [dict(player=k[0], style=k[1], cpu=k[2], cpu_style=k[3], native_cpu_level=k[4], side=k[5], mode=k[6],
                       capture_ids=[r['id'] for r in group], **summaries(group)) for k, group in sorted(matchups.items())]
    level8 = summaries([r for r in captures if r['identity']['cpu']['level']==menu_native_level
                        and r['capture_command'] and Path(r['capture_command'].get('screenshot','')).name==level_evidence.name]) if level_binding else None
    return dict(schema='footwork-coach.cpu-match-audit.v1', build=BUILD,
                native_modes=sorted({r['identity']['mode'] for r in captures}), **summaries(captures), by_matchup=by_matchup, menu_level8_evidence=level_binding, menu_level8=level8,
                training_input_calibration=calibration_reports, captures=captures, rejected=rejected, unstarted_runs=unstarted,
                scope='Offline CPU match captures. Native CPU level is preserved; menu level needs independent confirmation. '
                      'Win rate covers native-complete matches with observed automation start and resolved outcomes; decision sample coverage is separate. '
                      'Readback compares absolute masks by native source offset; transition-only scores independently check match timing. '
                      'A mask mismatch or match does not establish recommendation accuracy.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('captures', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--calibration', type=Path)
    parser.add_argument('--level-evidence', type=Path)
    parser.add_argument('--menu-native-level', type=int)
    args = parser.parse_args()
    report = run(args.captures.resolve(), args.calibration, args.level_evidence, args.menu_native_level)
    save(args.output, (encode(report)+'\n').encode())
    print(f"{report['complete_matches']} complete matches, {report['partial_captures']} partial captures, "
          f"{report['wins']} wins, {report['losses']} losses, win rate {report['win_rate']}")
