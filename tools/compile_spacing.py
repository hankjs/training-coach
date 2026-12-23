"""Derive local neutral reach profiles from repeated, continuous training traces."""
import argparse
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .reach_model import consensus, extract
else:
    from reach_model import consensus, extract

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'footwork-coach.lesson-profiles.v1'
MOVES = {18: (635, '2 + 弱'), 16: (612, '弱'), 128: (615, '中'), 256: (618, '强'),
         258: (631, '2 + 强'), 130: (640, '2 + 中'), 262: (643, '3 + 强'),
         132: (661, '6 + 中'), 260: (663, '6 + 强'), 136: (670, '4 + 中'), 264: (674, '4 + 强')}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def build_supports_push(first, target):
    return first['build_label']=='steam-build:26450656' and target['character']==10


def inspect(raw):
    frames, trial = raw['frames'], raw['trial']
    walk, wait, mask = trial['walk'], trial['wait'], trial['mask']
    move, command = MOVES[mask]
    start = walk + wait + 1
    require(wait >= 3 and walk >= 1 and len(frames) >= start + 30, 'truncated input')
    first = frames[0]
    a, b = frames[start-1]['players']
    require(a['character'] == 32 and a['style'] == 'modern' and b['style'] == 'classic'
            and a['facing_right'] is True and b['facing_right'] is False and a['x'] < b['x'],
            'unexpected matchup')
    require(first['paused'] and first['build_label'].startswith('steam-build:') and first['battle_instance'],
            'missing local anchor')
    # Elena cycles into action 3 at rest. Restrict that observation to her
    # build and still require stationary, action-bound training evidence.
    idle = (1,2,3) if b['character']==29 and first['build_label']=='steam-build:26450656' else (1,2)
    crouch = b['action_id']==4 and b['state_name']=='SIT'
    if crouch:
        idle = (4,)
    dummy_mask = 2 if crouch else 0
    require(a['state_name']=='FOOTWORK' and b['state_name']==('SIT' if crouch else 'FOOTWORK') and b['action_id'] in idle
            and a['action_id'] == 11 and a['y'] == b['y'] == 0, 'not standing after approach')
    for j, p in enumerate((a,b)):
        require(p['x'] == frames[start-2]['players'][j]['x'] and not any(p[k] for k in
                ('hitstun','blockstun','hitstop')) and p['input_absolute']==(dummy_mask if j else 0), 'not stationary')
    hit, active, ended = None, [], False
    max_push = 0
    for i, s in enumerate(frames):
        c = s['context']
        require(c['mode'] == 2 and c['training_verified'] is True and c['network_checked'] is True
                and c['network_battle'] is False and not s['recording_playing'], 'not local training')
        require(all(s[k] == first[k] for k in ('build_label','battle_instance','round','segment_key'))
                and s['source_frame'] == first['source_frame']+i and s['frame'] == first['frame']+i
                and s['paused'] == (i == 0), 'discontinuous trace')
        p, q = s['players']
        require(all(x[k] == y[k] for x,y in ((p,a),(q,b)) for k in ('character','style','facing_right')),
                'identity change')
        require(s['objects']['known'] and s['objects']['count'] == 0, 'objects present')
        expected = 4 if 1 <= i <= walk else mask if start <= i < start+2 else 0
        absolute = (expected & ~12) | ((expected & 4)<<1) | ((expected & 8)>>1)
        require(p['input_relative'] == expected and p['input_absolute'] == absolute
                and q['input_absolute']==dummy_mask and q['input_relative']==dummy_mask, 'input mismatch')
        require(p['hp'] == a['hp'] and not q['blockstun'], 'unexpected contact')
        if i < start:
            require(q['hp'] == b['hp'] and not q['hitstun'], 'early contact')
            continue
        if i == start:
            require(p['action_id'] == move and p['action_frame'] == 0, 'unexpected action')
        if p['action_id'] != move:
            ended = True
        boxes = p['boxes']
        require(boxes['complete'] and not boxes['errors'], 'incomplete collision data')
        if boxes['strike']:
            require(not ended, 'second attack')
            active.append(i)
        if hit is None:
            if q['hp'] < b['hp']:
                # These Ken damage reactions have no stun counter on contact.
                reaction = (first['build_label']=='steam-build:26450656' and b['character']==10
                            and q['state_name']=='DAMAGE' and q['hitstun']==0 and q['hitstop']>0
                            and (b['action_id'],move,q['action_id'],b['hp']-q['hp']) in
                            {(1,643,274,900),(2,643,274,900),(4,643,274,900),(1,663,252,900),(4,663,245,900),(1,674,244,800)})
                require((q['hitstun'] > 0 or reaction) and i in active and p['hitstop'] > 0, 'ambiguous damage')
                hit = i
            else:
                # A stationary dummy can be displaced by the attacker's pushbox.
                # Record the observed movement and reject independent movement.
                push = q['x']-b['x']
                if push:
                    require(push>=max_push and p['x']>a['x'] and abs(q['x']-p['x']-.7)<.0001
                            and build_supports_push(first,b), 'unexplained target displacement')
                    max_push=push
                elif max_push:
                    raise ValueError('target returned during approach')
                require(q['action_id'] in idle and q['y']==0 and q['hp'] == b['hp'] and q['state_name'] == b['state_name']
                        and not q['hitstun'] and not q['hitstop'], 'target changed')
    # A multi-hit move can still have later active frames after confirmed
    # first contact. A whiff, in contrast, must include the full strike.
    require(active and (hit is not None or active[-1] < len(frames)-1), 'missing active interval')
    require(all(s['players'][0]['action_id']==move for s in frames[start:active[-1]+1]),'interrupted action')
    require(hit is not None or ended or frames[-1]['players'][0]['action_frame'] >= 28, 'incomplete miss')
    binding = (first['build_label'], b['character'], a['action_id'], b['action_id'], move, mask, command)
    target = frames[hit]['players'][1] if hit is not None else None
    events = []
    for index in range(start,len(frames)):
        p,q=frames[index]['players']
        loss=frames[index-1]['players'][1]['hp']-q['hp']
        if loss>0:
            events.append(dict(elapsed=index-start+1,action=p['action_id'],active_frame=p['action_frame'],
                               damage=loss,target_action=q['action_id'],state=q['state_name'],hitstun=q['hitstun'],
                               hitstop=q['hitstop'],own_hitstop=p['hitstop'],distance=q['x']-p['x']))
    hurt = b['boxes']
    require(hurt['complete'] and not hurt['errors'], 'unknown target boxes')
    return binding, dict(walk=walk,wait=wait,events=events,observed_frames=len(frames)-start,
                         hurt=[(v['left']-a['x'],v['right']-a['x'],v['bottom'],v['top']) for v in hurt.get('hurt') or []],
                         observed_damage=sum(e['damage'] for e in events),
                         reaction={k:target[k] for k in ('action_id','state_name','hitstop','hitstun','hp')} if target else None,
                         sweep=extract(frames,start,move) if hit is None else None,
                         target_push_before_contact=max_push, distance=b['x']-a['x'], own_frame=a['action_frame'], opponent_frame=b['action_frame'],
                         contact=hit-start+1 if hit is not None else None, frame=first['frame'],
                         instance=first['battle_instance'], segment=first['segment_key'], source=first['source_frame'])


def effect(row):
    return tuple(tuple(e[k] for k in ('elapsed','damage','target_action','hitstun','hitstop','own_hitstop'))
                 for e in row['events'])


def derive(binding, rows, curriculum):
    build, opponent, own_start, other_start, move, mask, command = binding
    groups = defaultdict(list)
    for row in rows:
        groups[row['distance']].append(row)
    require(len({(x['instance'],x['segment'],x['frame'],x['source']) for x in rows}) == len(rows), 'reused trial')
    hits, misses = [], []
    for distance, samples in sorted(groups.items()):
        outcomes = {s['contact'] is not None for s in samples}
        require(len(outcomes) == 1, 'inconsistent contact')
        if len(samples) >= 3:
            (hits if True in outcomes else misses).append(distance)
    require(len(hits) >= 3 and misses and min(misses) > max(hits), 'need three repeated hits and a farther repeated miss')
    require(all(s['contact'] is not None for s in rows if s['distance'] <= max(hits)), 'unresolved gap')
    # A later active frame may reach farther. Never assign that hit the
    # timing of a closer one. Retain every sample in the boundary audit.
    runs = []
    for d in hits:
        times = {effect(s) for s in groups[d]}
        require(len(times)==1, 'inconsistent timing at one distance')
        t = next(iter(times))
        if not runs or runs[-1][0]!=t:
            runs.append((t,[]))
        runs[-1][1].append(d)
    profiles=[]
    for signature,stable in runs:
        if len(stable)<3:
            continue
        matched = [s for d in stable for s in groups[d]]
        if all(effect(s)==signature for s in rows if min(stable)<=s['distance']<=max(stable)):
            profiles.append(make_profile(binding, rows, curriculum, matched))
    require(profiles,'need three distances with matching observed effects')
    return profiles


def make_profile(binding, rows, curriculum, matched):
    build, opponent, own_start, other_start, move, mask, command = binding
    links = curriculum['characters']['ingrid']['action_links'][str(move)]['moves']
    require(len(links) == 1, 'ambiguous move')
    option = links[0]
    move_row = next(m for m in curriculum['characters']['ingrid']['moves'] if m['id'] == option)
    require(command in move_row['modern_routes'], 'unmapped command')
    return response_profile(binding,rows,matched,option)


def response_profile(binding, rows, matched, option):
    build, opponent, own_start, other_start, move, mask, command = binding
    digest = hashlib.sha256((''.join(sorted(x['sha256'] for x in rows))+'|'+''.join(sorted(x['sha256'] for x in matched))).encode()).hexdigest()
    evidence = dict(level='game_verified', id=digest, test_id='neutral-'+digest, passed=True,
                    source='local_game_test', samples=len(matched),
                    recorded_at=datetime.fromtimestamp(max(x['epoch'] for x in rows), timezone.utc).isoformat())
    plan = dict(source='local_observed_recipe', build=build, style='modern', character=32,
                runtime_verified=True, steps=[dict(relative_mask=mask,frames=2),dict(relative_mask=0,frames=1)])
    profile = dict(kind='response', id='spacing-'+digest, build=build, own_character=32,
                   opponent_character=opponent, style='modern', opponent_style='classic', evidence=evidence,
                   topic='spacing', option_id=option, own_action_id=move, own_start_action_id=own_start,
                   opponent_action_id=other_start, own_state='FOOTWORK', opponent_state='SIT' if other_start==4 else 'FOOTWORK',
                   opponent_phase='neutral', distance_unit='native_x', range_method='bounded_context_test',
                   facing='toward', opponent_facing='toward', own_facing_right=True, own_ready='free',
                   input_frames=0, travel_frames=0, startup_frames=matched[0]['contact'], window_kind='none',
                   timing_method='measured_input_to_contact', resources={}, objects_count=0, expected_contact='hit',
                   plan_scope='first_response_only', command=command, plan=plan,
                   observed_frames=[e["elapsed"] for e in matched[0]["events"]],
                   observed_hits=[e['damage'] for e in matched[0]['events']])
    first_hit = matched[0]['events'][0]
    if first_hit['hitstun']==0 and first_hit.get('state')=='DAMAGE':
        profile['zero_stun_reaction'] = [first_hit[k] for k in ('target_action','hitstop','own_hitstop')]
    for name in ('distance','own_frame','opponent_frame','own_y','opponent_y','own_dx','opponent_dx','opponent_dy'):
        profile[name+'_min'] = min(s.get(name,0) for s in matched)
        profile[name+'_max'] = max(s.get(name,0) for s in matched)
    return profile


def projection_warnings(model, buckets):
    # A geometric intersection does not establish a hit. Hide predictions
    # from the first observed disagreement outward for this exact pose.
    warnings = []
    for binding, rows in sorted(buckets.items()):
        build, opponent, _, pose, move, _, _ = binding
        if build!=model['build'] or move!=model['action']:
            continue
        differences = []
        for s in rows:
            if not s['hurt']:
                continue
            predicted = next((t for t,strikes in model['sweep'] if any(
                a[0]<=b[1] and a[1]>=b[0] and a[2]<=b[3] and a[3]>=b[2]
                for a in strikes for b in s['hurt'])),None)
            if predicted!=s['contact']:
                differences.append(s['distance'])
        if differences:
            warnings.append([opponent,pose,min(differences)])
    return warnings


def compile_files(paths, curriculum, cache=None):
    buckets = defaultdict(list)
    audit = dict(rejected={}, pending=[], accepted={}, trajectories=[])
    for path in sorted(paths):
        try:
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            result = cache.get(digest) if cache else None
            if result is None:
                result = inspect(json.loads(data))
                if cache:
                    cache.put(digest, result)
            key, row = result
            row.update(file=path.name, sha256=digest,
                       epoch=int(path.stem.split('-')[1])/1000)
            buckets[key].append(row)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            audit['rejected'][path.name] = str(exc)
    profiles = []
    candidates = defaultdict(list)
    for binding,rows in buckets.items():
        build, _, _, _, action, mask, command = binding
        candidates[build,action,mask,command].extend(rows)
    reach = []
    for (build,action,mask,command),rows in sorted(candidates.items()):
        model = consensus(rows)
        if model:
            reach.append(dict(**model,build=build,action=action,mask=mask,command=command))
            warnings = projection_warnings(reach[-1], buckets)
            if warnings:
                reach[-1]['uncertain'] = warnings
            audit['trajectories'].append(dict(build=build,action=action,mask=mask,
                sources=sorted(r['sha256'] for r in rows if r.get('sweep'))))
        for row in rows:
            row.pop('sweep',None)
    for binding, rows in sorted(buckets.items()):
        try:
            variants = derive(binding, rows, curriculum)
        except ValueError as exc:
            audit['pending'].append(dict(binding=binding, reason=str(exc), trials=rows))
        else:
            profiles.extend(variants)
            for p in variants:
                audit['accepted'][p['id']] = []
            for row in rows:
                p = next((v for v in variants if v['distance_min']<=row['distance']<=v['distance_max']),variants[0])
                audit['accepted'][p['id']].append(row)
    return dict(schema=SCHEMA, profiles=profiles, reach=reach), audit


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    pack = json.loads((ROOT/'reframework/data/FootworkCoach/knowledge_pack.json').read_text())
    profiles, audit = compile_files(args.directory.glob('measure-*.json'), pack['curriculum'])
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in [('spacing-audit',audit),('lesson_profiles',profiles)]:
        (args.output/(name+'.json')).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    print('profiles',len(profiles['profiles']),'pending',len(audit['pending']),'rejected',len(audit['rejected']))
