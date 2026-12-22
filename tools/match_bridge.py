"""Replay verified neutral training captures through the offline live input entry.

The training observations are preserved; slot, facing and descriptor variants
are simulated. No game, device or native action is executed.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import shutil
import subprocess

if __package__:
    from .archive_io import digest, encode, save
else:
    from archive_io import digest, encode, save

ROOT = Path(__file__).resolve().parents[1]
BUILD = 'steam-build:26450656'
BUTTONS = {16: 16, 32: 32, 64: 512, 128: 64, 256: 128, 512: 2048}
VARIANTS = [('base', 1, False, 0), ('reflected', 1, True, 5),
            ('other_side', 2, False, 1), ('both', 2, True, 6)]
NEGATIVES = ['no_profiles', 'distance_mismatch', 'objects_unknown']
FIRST_FRAME_VARIANTS = [('native_previous_'+name,side,reflect,device) for name,side,reflect,device in VARIANTS]
NATIVE_PREVIOUS_NEGATIVES = [('native_previous_partial_consistent',False), ('native_previous_partial_conflict',False),
                             ('native_previous_complete_conflict',False), ('native_previous_partial_first',True),
                             ('native_previous_absent_first',True), ('native_previous_moving_first',True)]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def literal(value):
    if isinstance(value, dict):
        return '{' + ','.join('[' + literal(k) + ']=' + literal(v) for k, v in value.items()) + '}'
    if isinstance(value, list):
        return '{' + ','.join(map(literal, value)) + '}'
    if isinstance(value, str):
        quoted = ''.join('\\%03d' % ord(c) if ord(c) < 32 else '\\' + c if c in '\\"' else c for c in value)
        return '"' + quoted + '"'
    if value is None:
        return 'nil'
    return encode(value)


def physical_input(mask, facing_right):
    """Independent entry-mask expectation from the measured ordinary buttons."""
    require(type(mask) is int and 0 <= mask < 1024 and type(facing_right) is bool, 'invalid neutral mask')
    require(mask % 4 != 3 and mask % 16 < 12, 'opposing directions')
    direction = mask & 3
    if mask & 4:
        direction += 8 if facing_right else 4
    if mask & 8:
        direction += 4 if facing_right else 8
    return direction + sum(entry for flag, entry in BUTTONS.items() if mask & flag)


def plan_masks(profile):
    return [step['relative_mask'] for step in profile['plan']['steps'] for _ in range(step['frames'])]


def matches_neutral(profile, frames):
    """Independently check selected spacing contract against the source frames."""
    before, now = frames
    mine, other = now['players']
    prior, old_other = before['players']
    if (profile['topic'], profile['window_kind'], profile['opponent_phase'], profile['own_ready']) != ('spacing', 'none', 'neutral', 'free'):
        return False
    if (profile['build'], profile['own_character'], profile['style'], profile['opponent_character'], profile['opponent_style']) != (
            now['build_label'], mine['character'], mine['style'], other['character'], other['style']):
        return False
    if (profile['own_start_action_id'], profile['own_state'], profile['opponent_action_id'], profile['opponent_state']) != (
            mine['action_id'], mine['state_name'], other['action_id'], other['state_name']):
        return False
    neutral = {'FOOTWORK', 'STAND', 'SIT', 'WALK', 'DUCK_WALK'}
    if any(p['state_name'] not in neutral or p['y'] > .08 or any(p[k] != 0 for k in ('hitstun', 'blockstun', 'hitstop')) for p in (mine, other)):
        return False
    if type(mine['facing_right']) is not bool or type(other['facing_right']) is not bool or mine['x'] == other['x']:
        return False
    if mine['facing_right'] != (other['x'] > mine['x']) or (other['facing_right'] == (mine['x'] > other['x'])) != (profile['opponent_facing'] == 'toward'):
        return False
    if now['objects'].get('known') is not True or now['objects'].get('count') != profile['objects_count']:
        return False
    sign = -1 if mine['facing_right'] != profile.get('own_facing_right', mine['facing_right']) else 1
    observed = dict(own_frame=mine['action_frame'], opponent_frame=other['action_frame'], own_y=mine['y'], opponent_y=other['y'],
                    own_dx=sign*(mine['x']-prior['x']), opponent_dx=sign*(other['x']-old_other['x']),
                    opponent_dy=other['y']-old_other['y'], distance=abs(mine['x']-other['x']))
    if not all(profile[k+'_min'] <= value <= profile[k+'_max'] for k, value in observed.items()):
        return False
    for field, bound in profile.get('resources', {}).items():
        if field == 'drive_min':
            if mine.get('drive', -math.inf) < bound:
                return False
        elif field == 'drive_max':
            if mine.get('drive', math.inf) > bound:
                return False
        elif field == 'stocks_min':
            if mine.get('sun_crests', mine.get('stocks', -math.inf)) < bound:
                return False
        elif mine.get(field) != bound:
            return False
    return True


def select_trials(archive, pack, audit):
    records = []
    for profile in pack['profiles']:
        if profile.get('topic') != 'spacing' or profile.get('opponent_phase') != 'neutral' or profile.get('window_kind') != 'none':
            continue
        ident = profile['id']
        require(profile['evidence']['level'] == 'game_verified' and profile['evidence']['passed'] is True
                and profile['plan']['runtime_verified'] is True, 'unverified neutral profile: '+ident)
        hit = next((item for item in audit['accepted'][ident] if item['contact'] is not None
                    and profile['distance_min'] <= item['distance'] <= profile['distance_max']), None)
        require(hit is not None, 'no in-range hit source: '+ident)
        name = hit['file']
        require(Path(name).name == name, 'invalid source filename: '+name)
        path = archive/'raw'/name
        data = path.read_bytes()
        require(digest(data) == hit['sha256'], 'training source SHA differs: '+name)
        source = json.loads(data)
        trial = source['trial']
        index = trial['walk'] + trial['wait']
        contact = hit['contact']
        require(type(index) is int and type(contact) is int and index >= 1 and contact > 0
                and index+contact < len(source['frames']), 'invalid source frame interval: '+name)
        frames = source['frames'][index-1:index+1]
        before, now = frames
        landed = source['frames'][index+contact]
        require(all(now[k] == before[k] for k in ('battle_instance','segment_key','round','build_label'))
                and now['frame'] == before['frame']+1 and now['source_frame'] == before['source_frame']+1
                and now['build_label'] == BUILD and now['context']['mode'] == 2
                and now['context']['training_verified'] is True and now['context']['network_battle'] is False,
                'source context/clock differs: '+name)
        require(trial['walk'] == hit['walk'] and trial['wait'] == hit['wait'] and trial['mask'] == plan_masks(profile)[0]
                and now['source_frame'] == hit['source']+index
                and abs(now['players'][0]['x']-now['players'][1]['x']) == hit['distance']
                and matches_neutral(profile, frames), 'source/profile inputs differ: '+name)
        trace=source['frames'][index:]
        require(all(b['frame']==a['frame']+1 and b['source_frame']==a['source_frame']+1
                    and all(a[k]==b[k] for k in ('battle_instance','segment_key','round','build_label'))
                    for a,b in zip(trace,trace[1:]))
                and all([(p['character'],p['style']) for p in row['players']]
                        ==[(profile['own_character'],profile['style']),(profile['opponent_character'],profile['opponent_style'])]
                        for row in trace), 'source trace identity/clock differs: '+name)
        masks=plan_masks(profile)
        recorded_masks=[row['players'][0]['input_relative'] for row in trace[1:len(masks)+1]]
        require(masks==[trial['mask'],trial['mask'],0] and recorded_masks==masks, 'source trace input sequence differs: '+name)
        contacts=[]
        for elapsed,(a,b) in enumerate(zip(trace,trace[1:]),1):
            damage=a['players'][1]['hp']-b['players'][1]['hp']
            if damage>0:
                contacts.append((elapsed,damage))
        require(source['summary']['hit'] is True and landed['players'][0]['action_id'] == profile['own_action_id']
                and bool(contacts) and contact==contacts[0][0]==profile['startup_frames']
                and [elapsed for elapsed,_ in contacts]==profile['observed_frames']
                and [damage for _,damage in contacts]==profile['observed_hits']
                and sum(damage for _,damage in contacts)==hit['observed_damage'],
                'source hit did not resolve: '+name)
        records.append(dict(file=name, sha256=hit['sha256'], source_profile=ident, source_command=profile['command'],
                            source_mask=trial['mask'], opponent=profile['opponent_character'], distance=hit['distance'],
                            before_source=before['source_frame'], decision_source=now['source_frame'], contact_source=landed['source_frame'],
                            source_relative_masks=recorded_masks, observed_contacts=[dict(elapsed=t,damage=d) for t,d in contacts],
                            _frames=frames))
    require(bool(records), 'no neutral source records')
    return records


LUA = r'''
package.path='./reframework/autorun/?.lua;'..package.path
local U=require('FootworkCoach/util')
local Context=require('FootworkCoach/match_context')
local Profiles=require('FootworkCoach/lesson_profiles')
local Runtime=require('FootworkCoach/match_runtime')
local function make_db(data)
    local db=Profiles.new(function()return data end)
    assert(db:reload())
    return db
end
local function reflected(mask)
    return bit.band(mask,bit.bnot(12))+bit.band(mask,4)*2+bit.band(mask,8)/2
end
local function variant(frames,side,reflect)
    local list=U.copy(frames)
    for _,s in ipairs(list)do
        if side==2 then s.players[1],s.players[2]=s.players[2],s.players[1]end
        for i,p in ipairs(s.players)do
            if p.side then p.side=i end
            -- Keep the two observation paths independent. Only the dedicated
            -- first-frame variant receives simulated native previous positions.
            p.previous_x=nil;p.previous_y=nil
            if reflect then
                p.x=-p.x;p.facing_right=not p.facing_right
                if p.input_absolute then p.input_absolute=reflected(p.input_absolute)end
                for _,key in ipairs({'strike','hurt','other'})do
                    for _,box in ipairs(p.boxes and p.boxes[key]or{})do
                        box.left,box.right=-box.right,-box.left
                    end
                end
            end
        end
    end
    return list
end
local function object(data)
    local td={}
    function td:get_field(key)
        assert(data[key]~=nil,key)
        return {get_data=function()return data[key]end}
    end
    function td:get_full_name()return 'app.BattleHudManager'end
    function data:get_type_definition()return td end
    return data
end
local function session(list,side,device,db,curriculum,first_frame)
    local snapshot=first_frame and list[2]or list[1]
    local activation_source,first_response_source
    local desc=object({Rule=object({GameMode=3}),IsNetwork=false,SelfSessionMemberindex=-1})
    local fighters={}
    for i,p in ipairs(snapshot.players)do
        fighters[i]=object({CtrlType=i==side and 0 or 2,PadId=i==side and device or (device+1)%16,
            FighterId=p.character,AILevel=i==side and 0 or 7,SessionMemberIndex=-1,CommandType=p.style=='modern'and 1 or 0})
    end
    function desc:get_address()return 501 end
    function desc:call(method,i)assert(method=='getPlayerFighterDesc');return fighters[i+1]end
    local hud=object({['<BattleDesc>k__BackingField']=desc})
    local gui=object({['<Hud>k__BackingField']=object({mHudManagerList={get_elements=function()return{hud}end}})})
    local net=object({['<Session>k__BackingField']=object({['<FGBattle>k__BackingField']=object({
        ['<BattleRule>k__BackingField']=object({GameMode=0})})})})
    local adapter={context=Context.context,config={build_label=snapshot.build_label,side=0},sdk={
        get_managed_singleton=function(name)
            if name=='app.GuiManager'then return gui elseif name=='app.network.NetworkManager'then return net end
        end},decode_style=function(_,v)return v==1 and 'modern'or'classic'end}
    function adapter:snapshot()snapshot.context=self:context();return snapshot end
    function adapter:input_snapshot()
        local light=U.copy(self:snapshot())
        assert(activation_source==nil,'multiple activation observations')
        activation_source=light.source_frame
        light.objects=nil
        for _,p in ipairs(light.players)do p.boxes=nil;p.previous_x=nil;p.previous_y=nil end
        return light
    end
    local input={ready=true,array_boundary=true,mapped_api={get_layer={call=function()
        return {get_address=function()return 88 end}end}},native_device=function(_,s)assert(s==side);return device end}
    local live=Runtime.new({input=input,knowledge={pack={curriculum=curriculum}},profiles=db,config={topics={spacing=true}}},adapter)
    local count,point=0,nil
    live.on_sample=function(s,_,c,p)
        assert(c.side==side and c.device==device and c.cpu_level==7 and c.mode==3)
        if count==0 then first_response_source=s.source_frame end
        count=count+1;point=p
    end
    assert(live:enable('auto'))
    assert(activation_source==(first_frame and list[2]or list[1]).source_frame,'wrong activation observation')
    assert(live.binding.side==side and live.binding.device==device and live.binding.descriptor==501)
    assert(live:request(88,(device+1)%16)==nil and live.active=='auto')
    local function submit(raw)return live:deliver(assert(live:request(88,device)),raw or 0)end
    assert(submit()==nil and count==0,'start must first arm neutral')
    snapshot=list[2]
    local actual=submit()or 0
    assert((submit()or 0)==actual and count==1 and first_response_source==list[2].source_frame,'first live response or same-frame reuse changed')
    return live,point,actual,submit,function(offset)
        snapshot=U.copy(list[2]);snapshot.frame=snapshot.frame+offset;snapshot.source_frame=snapshot.source_frame+offset
        local value=submit()or 0
        assert((submit()or 0)==value and count==1+offset,'continued frame request changed')
        return value
    end,activation_source,first_response_source
end
local function line(fields)
    for _,value in ipairs(fields)do assert(not tostring(value):find('[\t\r\n]'),'invalid report field')end
    print(table.concat(fields,'\t'))
end
local function test_case(index,frames,side,reflect,device,label,first_frame,db,empty,curriculum,profiles)
    local list=variant(frames,side,reflect)
    local partial=label=='native_previous_partial_consistent'or label=='native_previous_partial_conflict'or label=='native_previous_partial_first'
    local contradictory=label=='native_previous_complete_conflict'or label=='native_previous_partial_conflict'
    local absent=label=='native_previous_absent_first'
    local moving=label=='native_previous_moving_first'
    if (first_frame or partial or contradictory) and not absent then
        for i,p in ipairs(list[2].players)do
            p.previous_x=list[1].players[i].x;p.previous_y=list[1].players[i].y
        end
        if partial then
            list[2].players[3-side].previous_x=nil
            if label=='native_previous_partial_conflict'then list[2].players[3-side].previous_y=nil end
        end
        if contradictory or moving then list[2].players[side].previous_x=list[2].players[side].previous_x+1 end
    end
    if label=='distance_mismatch'then
        for _,s in ipairs(list)do local me=s.players[side];s.players[3-side].x=me.x+(me.facing_right and 100 or -100)end
    elseif label=='objects_unknown'then
        for _,s in ipairs(list)do s.objects={known=false}end
    end
    local negative=label=='no_profiles'or label=='distance_mismatch'or label=='objects_unknown'or partial or contradictory or absent or moving
    local live,point,raw,submit,advance,activation_source,first_response_source=session(list,side,device,label=='no_profiles'and empty or db,curriculum,first_frame)
    local d=assert(live.decision)
    local id=d.profile_id or '';local option_id='';local relative={d.relative_mask};local digital={raw}
    if negative then
        assert(id=='','negative case selected measured profile')
        for _,o in ipairs(point and point.options or{})do
            assert(not(o.feasibility and o.feasibility.runtime_verified and o.feasibility.applicable and o.plan),'negative measured option')
        end
    else
        local p=assert(profiles[id],'missing selected profile')
        assert(point and point.topic=='spacing'and point.frame==list[2].frame and point.side==side)
        local binding=assert(point._binding)
        assert(binding.frame==list[2].frame and binding.own_character==p.own_character and binding.opponent_character==p.opponent_character
            and binding.own_style==p.style and binding.opponent_style==p.opponent_style and binding.build==p.build and binding.mode==3)
        local chosen
        for _,o in ipairs(point.options)do
            local f=o.feasibility
            if f and f.profile_id==id and f.applicable==true and f.runtime_verified==true and o.plan and o.plan.runtime_verified==true then
                assert(not chosen,'ambiguous selected option');chosen=o
            end
        end
        assert(chosen and chosen.id==p.option_id and chosen.command==d.command and d.command==p.command,'selected command differs')
        assert(chosen.plan.build==p.build and chosen.plan.character==p.own_character and chosen.plan.style==p.style)
        assert(#chosen.plan.steps==#p.plan.steps)
        local sequence={}
        for i,step in ipairs(p.plan.steps)do
            assert(chosen.plan.steps[i].relative_mask==step.relative_mask and chosen.plan.steps[i].frames==step.frames)
            for _=1,step.frames do sequence[#sequence+1]=step.relative_mask end
        end
        assert(d.relative_mask==sequence[1],'first mask differs')
        for i=2,#sequence do
            digital[i]=advance(i-1)
            local step=assert(live.decision)
            assert(step.profile_id==id and step.command==d.command and step.relative_mask==sequence[i],'continued plan differs')
            relative[i]=step.relative_mask
        end
        option_id=chosen.id
    end
    assert(submit(16)==nil and not live.active,'physical takeover failed')
    line({index,label,side,device,tostring(list[2].players[side].facing_right),id,d.command,option_id,
        table.concat(relative,','),table.concat(digital,','),activation_source,first_response_source})
end
'''


def parse_result(line):
    index, label, side, device, facing, ident, command, option, relative, digital, activation, response = line.split('\t')
    require(facing in ('true','false'), 'unknown result facing')
    return int(index), dict(case=label, side=int(side), device=int(device), facing_right=facing=='true',
                            profile_id=ident or None, command=command, option_id=option or None,
                            relative_masks=list(map(int, relative.split(','))), delivered_masks=list(map(int, digital.split(','))),
                            activation_source=int(activation), first_response_source=int(response))


def check_result(record, variant, profiles):
    actual = variant['profile_id']
    expected_raw = [physical_input(mask, variant['facing_right']) for mask in variant['relative_masks']]
    require(expected_raw == variant['delivered_masks'], 'live input differs from independent entry mapping')
    if variant['case'] in NEGATIVES or variant['case'] in dict(NATIVE_PREVIOUS_NEGATIVES):
        require(actual is None, 'negative case selected measured profile')
        variant['selection'] = 'no_measured_profile'
        return
    require(actual in profiles, 'unrecognized selected profile')
    chosen = profiles[actual]
    require(matches_neutral(chosen, record['_frames']) and chosen['plan']['runtime_verified'] is True,
            'selected contract does not fit the source observation')
    require(variant['command'] == chosen['command'] and variant['option_id'] == chosen['option_id']
            and variant['relative_masks'] == plan_masks(chosen),
            'selected profile, command and delivered plan differ')
    variant['selection'] = 'same_source_profile' if actual == record['source_profile'] else 'other_applicable_profile'


def check_first_frame(record, base, first_frame):
    fields=('side','device','facing_right','profile_id','command','option_id','relative_masks','delivered_masks')
    require(all(base[k]==first_frame[k] for k in fields), 'first-frame response differs from consecutive observation')
    previous=record['_frames'][0]['players']
    reflected=first_frame['facing_right']!=record['_frames'][1]['players'][0]['facing_right']
    ordered=previous if first_frame['side']==1 else previous[::-1]
    require(first_frame['activation_source']==first_frame['first_response_source']==record['decision_source'], 'first-frame activation source differs')
    first_frame.update(previous_position_source=record['before_source'],
                       simulated_previous_positions=[dict(x=-p['x'] if reflected else p['x'],y=p['y']) for p in ordered],
                       observation_mode='simulated_native_pos_old')


def describe_previous_negative(record,case):
    label=case['case']
    first_frame=dict(NATIVE_PREVIOUS_NEGATIVES)[label]
    previous=[dict(x=p['x'],y=p['y']) for p in record['_frames'][0]['players']]
    if label in ('native_previous_partial_consistent','native_previous_partial_conflict','native_previous_partial_first'):
        del previous[1]['x']
    if label=='native_previous_partial_conflict':
        del previous[1]['y']
    if label in ('native_previous_complete_conflict','native_previous_partial_conflict','native_previous_moving_first'):
        previous[0]['x']+=1
    if label=='native_previous_absent_first':
        previous=[{},{}]
    require(case['activation_source']==(record['decision_source'] if first_frame else record['before_source'])
            and case['first_response_source']==record['decision_source'], 'negative activation source differs')
    case.update(previous_position_source=record['before_source'],
                simulated_previous_positions=previous, observation_mode='simulated_invalid_native_pos_old')


def run(archive, executable=None, root=ROOT):
    profile_path = archive/'derived/lesson_profiles.json'
    audit_path = archive/'derived/spacing-audit.json'
    knowledge_path = root/'reframework/data/FootworkCoach/knowledge_pack.json'
    inputs = {path: path.read_bytes() for path in (profile_path, audit_path, knowledge_path)}
    pack, audit, knowledge = (json.loads(inputs[path]) for path in inputs)
    records = select_trials(archive, pack, audit)
    profiles = {p['id']: p for p in pack['profiles']}
    native = shutil.which(executable or 'luajit')
    require(native is not None, 'LuaJIT executable unavailable')
    native = Path(native).resolve()
    dependencies = [Path(__file__),native,*sorted((root/'reframework/autorun/FootworkCoach').glob('*.lua'))]
    dependency_hashes = {p:digest(p.read_bytes()) for p in dependencies}
    program = LUA + '\nlocal pack=' + literal(pack) + '\nlocal curriculum=' + literal(knowledge['curriculum']) + '''
local db=make_db(pack)
local empty=make_db({schema=pack.schema,profiles={}})
local profiles={};for _,p in ipairs(pack.profiles)do profiles[p.id]=p end
'''
    for first in range(0,len(records),32):
        calls = []
        expected = []
        for index in range(first,min(first+32,len(records))):
            frames = records[index]['_frames']
            calls.append('local frames='+literal(frames))
            cases=([(*v,False) for v in VARIANTS]+[(n,1,False,0,False) for n in NEGATIVES]
                   +[(*v,True) for v in FIRST_FRAME_VARIANTS]+[(n,1,False,0,f) for n,f in NATIVE_PREVIOUS_NEGATIVES])
            for name,side,reflect,device,first_frame in cases:
                calls.append(f'test_case({index},frames,{side},{literal(reflect)},{device},{literal(name)},{literal(first_frame)},db,empty,curriculum,profiles)')
                expected.append((index,name,side,device,frames[1]['players'][0]['facing_right'] != reflect,
                                 frames[1 if first_frame else 0]['source_frame'],frames[1]['source_frame']))
        result = subprocess.run([str(native),'-'], cwd=root, input=program+'\n'+'\n'.join(calls), text=True, capture_output=True)
        require(result.returncode == 0, 'live bridge failed: '+result.stderr)
        lines = result.stdout.splitlines()
        require(len(lines) == len(expected), 'missing live bridge result')
        for line,key in zip(lines,expected,strict=True):
            index,variant = parse_result(line)
            require((index,variant['case'],variant['side'],variant['device'],variant['facing_right'],
                     variant['activation_source'],variant['first_response_source']) == key, 'bridge case identity differs')
            check_result(records[index],variant,profiles)
            records[index].setdefault('cases',[]).append(variant)
    counts = Counter()
    first_frame_counts=Counter()
    previous_negative_counts=Counter()
    source_by_profile = {r['source_profile']:r['sha256'] for r in records}
    for record in records:
        positive = record['cases'][:len(VARIANTS)]
        require(len({r['profile_id'] for r in positive})==1 and len({tuple(r['relative_masks']) for r in positive})==1,
                'slot or facing changed selected plan')
        counts[positive[0]['selection']] += 1
        first_case=len(VARIANTS)+len(NEGATIVES)
        negative_start=first_case+len(FIRST_FRAME_VARIANTS)
        for case,first_frame in zip(positive,record['cases'][first_case:negative_start],strict=True):
            require(first_frame['case']=='native_previous_'+case['case'], 'first-frame case order differs')
            check_first_frame(record,case,first_frame)
            first_frame_counts[first_frame['selection']]+=1
        for case in record['cases'][negative_start:]:
            describe_previous_negative(record,case)
            previous_negative_counts[case['case']]+=1
        for case in record['cases']:
            if 'observation_mode' not in case:
                case['observation_mode']='consecutive_observations'
            if case['profile_id']:
                case['selected_profile_source_sha256'] = source_by_profile[case['profile_id']]
            elif case['case'] in NEGATIVES:
                counts[case['case']] += 1
        del record['_frames']
        require(digest((archive/'raw'/record['file']).read_bytes()) == record['sha256'], 'training source changed during replay')
    require(all(path.read_bytes() == data for path,data in inputs.items()), 'profile or knowledge inputs changed during replay')
    require(all(digest(path.read_bytes()) == sha for path,sha in dependency_hashes.items()), 'bridge implementation changed during replay')
    provenance = {str(p):digest(data) for p,data in inputs.items()}
    provenance.update({str(p):sha for p,sha in dependency_hashes.items()})
    return dict(schema='footwork-coach.match-bridge.v1', build=BUILD, source_records=len(records),
                positive_cases=len(records)*len(VARIANTS), negative_cases=len(records)*len(NEGATIVES), counts=dict(counts),
                native_previous_positive_cases=len(records)*len(FIRST_FRAME_VARIANTS), native_previous_counts=dict(first_frame_counts),
                native_previous_negative_cases=len(records)*len(NATIVE_PREVIOUS_NEGATIVES), native_previous_negative_counts=dict(previous_negative_counts),
                provenance=provenance, records=records,
                scope='Offline bridge. Consecutive cases activate on the first training snapshot and respond on the next after neutral arming. Separate native_previous positive cases activate and respond on that second snapshot; simulated native pos_old comes from the immediately preceding raw observation, with no preceding response callback. Both paths require identical selected profiles, commands and delivered masks for each slot and facing. Native previous position negatives exercise incomplete, conflicting, unavailable history and a nonzero first-frame displacement outside the recorded stationary condition. Mirroring, side and controller slots, descriptor, continuation frames and mismatch cases are simulations. Live request/deliver, measured-option selection, plan emission and controller takeover use shipping Lua. Negative cases verify absence of a measured profile; generic policy input remains possible and is recorded. No actual battle actions or success rate are inferred.')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('output',type=Path)
    options=parser.parse_args()
    report=run(options.archive.resolve())
    save(options.output,encode(report).encode())
    print(report['source_records'],report['positive_cases'],report['negative_cases'],report['counts'],report['native_previous_positive_cases'],report['native_previous_counts'],report['native_previous_negative_cases'],report['native_previous_negative_counts'])
