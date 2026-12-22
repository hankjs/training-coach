"""Replay a captured offline match through the deployed Lua and diagnose WALK vs SIT.

The probe is local to the analysis process. Inputs, package, and profile data
must match the closed capture. The report describes the sampled trajectory only.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from . import cpu_match_audit as audit, match_coverage as coverage, match_execution, match_motion
from .archive_io import digest, encode, save
from .match_bridge import literal

PROBE = Path(__file__).with_suffix('.lua')
LUA = r'''
package.path='./reframework/autorun/?.lua;'..package.path
local Runtime=require('FootworkCoach/match_runtime')
local Profiles=require('FootworkCoach/lesson_profiles')
local db=Profiles.new(function()return profile_data end)
assert(db:reload())
local current
local adapter={context=function()return current.context end,input_snapshot=function()return current end,
    snapshot=function()return current end}
local input={ready=true,array_boundary=true,native_device=function()return current.context.device end,
    mapped_api={get_layer={call=function()return{get_address=function()return 1 end}end}}}
local live=Runtime.new({input=input,config={topics=topics},profiles=db,knowledge={pack={curriculum=curriculum}}},adapter)
local function report(s, row)
    local fields={'D',s.round,s.source_frame}
    local function add(prefix, t)
        for key,value in pairs(t or {}) do
            local encoded=type(value)=='number' and string.format('%.17g',value) or tostring(value)
            fields[#fields+1]=prefix..key..'='..encoded
        end
    end
    for _,name in ipairs({'gate','movement','own','opponent','old_me','old_other'})do
        add(name..'.',row[name])
    end
    add('',{reached=row.reached,entered=row.entered,queued_mask=row.queued_mask,motion_id=row.motion_id,
        exit_line=row.exit_line,early_branch=row.early_branch})
    print(table.concat(fields,'\t'))
end
assert(loadfile(probe_path))().attach(live.policy,report)
local function step(s)
    current=s
    if not live.active then assert(live:enable('auto'));live.armed=true end
    local function send()return live:deliver(assert(live:request(1,s.context.device)),0)end
    local value=send()
    local row=assert(live.decision)
    assert(send()==value and live.decision==row,'Repeated callback changed decision')
    assert(live.display.row==row and live.display.frame==s.frame
        and live.display.right==s.players[s.context.side].facing_right,'Display buffer differs')
    local errors={}
    for _,key in ipairs({'command','topic','reason','relative_mask','profile_id','motion_id'})do
        if row[key]~=s.expected[key] then errors[#errors+1]=key end
    end
    if live.value~=s.expected.digital_mask or (value or 0)~=s.expected.digital_mask then
        errors[#errors+1]='digital_mask'
    end
    assert(#errors==0,'Recorded decision differs at '..s.round..'/'..s.source_frame..': '..table.concat(errors,','))
    print('R',s.round,s.source_frame)
end
'''


def parsed_value(value):
    try:
        return json.loads(value)
    except ValueError:
        return value


def parse_output(output, samples, side):
    """Require all source rows in order and one trace per broad neutral pair."""
    pending = None
    result, replayed = [], 0
    for line in output.splitlines():
        kind, round_no, source, *fields = line.split('\t')
        key = int(round_no), int(source)
        if kind == 'D':
            audit.require(pending is None, 'multiple probes for the same decision')
            diagnostic = {}
            for entry in fields:
                name, value = entry.split('=', 1)
                group, separator, leaf = name.partition('.')
                target = diagnostic.setdefault(group,{}) if separator else diagnostic
                field = leaf if separator else name
                audit.require(field not in target, 'ambiguous diagnostic field')
                target[field] = parsed_value(value)
            pending = key, diagnostic
            continue
        audit.require(kind == 'R' and not fields and replayed < len(samples), 'unexpected replay output')
        sample = samples[replayed]
        audit.require(key == (sample['round'],sample['source']), 'replay source order differs')
        own, other = match_motion.pair(sample,side)
        selected = ((own['action_id'], own['state_name'], other['action_id'], other['state_name']) == (9,'WALK',5,'SIT')
                    and coverage.free(own) and coverage.free(other))
        audit.require(selected == (pending is not None), 'production probe differs from broad coverage pair')
        if pending:
            audit.require(pending[0] == key, 'diagnostic source differs')
            trace = pending[1]
            for field in ('queued_mask','motion_id','early_branch'):
                trace.setdefault(field,None)
            previous = [
                dict(location=audit.location(p),relative_mask=p['decision']['relative_mask'])
                for p in samples[max(0,replayed-2):replayed]
                if p['round']==sample['round'] and sample['source']-p['source'] in (1,2)
            ]
            trace.update(location=audit.location(sample), decision=sample['decision'], objects=sample.get('objects'),
                         distance=abs(own['x']-other['x']), players=[player_state(p) for p in (own,other)],
                         previous_recorded_decisions=previous)
            result.append(trace)
        pending = None
        replayed += 1
    audit.require(pending is None and replayed == len(samples), 'incomplete replay')
    return result


def player_state(p):
    fields = (*match_motion.BINDING, 'previous_x','previous_y')
    return {key:p.get(key) for key in fields}


def summarize(rows):
    runs = []
    counts = Counter()
    entered_counts = Counter()
    actual_blockers = Counter()
    for row in rows:
        location = row['location']
        if not runs or runs[-1]['round'] != location['round'] or runs[-1]['end'] + 1 != location['source']:
            runs.append(dict(round=location['round'],start=location['source'],end=location['source'],frames=0))
        runs[-1]['end'] = location['source']
        runs[-1]['frames'] += 1
        for group in ('gate','movement','own','opponent'):
            for check, passed in row[group].items():
                if not passed:
                    counts[group+'.'+check] += 1
                    if row['entered']:
                        entered_counts[group+'.'+check] += 1
        if not row['reached']:
            actual_blockers['earlier:'+row['early_branch']] += 1
        elif not row['entered']:
            actual_blockers['outer_gate'] += 1
        elif row.get('motion_id') is None:
            actual_blockers['movement_predicates'] += 1
        else:
            actual_blockers['selected'] += 1
    return dict(frames=len(rows),runs=runs,gate_reached=sum(r['reached'] for r in rows),
                movement_entered=sum(r['entered'] for r in rows),actual_blockers=dict(actual_blockers),
                independent_failed_checks=dict(counts),failed_checks_when_movement_entered=dict(entered_counts))


def run(directory, match_id, deployment_path, profiles, knowledge, package=None):
    deployment_raw = deployment_path.read_bytes()
    deployment = json.loads(deployment_raw)
    package = package or Path(deployment['package'])
    package_sha = deployment['package_sha256']
    audit.require(digest(package.read_bytes()) == package_sha, 'deployed package checksum differs')
    paths = list(directory.glob(f'match-{match_id}-*.json.gz'))
    _, identity, command, data, sources, missing, manifest = audit.load_capture(directory, paths)
    audit.require(not missing and manifest and command['package_sha256'] == package_sha, 'capture/package binding differs')
    side = identity['side']
    receipt = audit.capture_status(directory, match_id, identity, command, sources, data['frames'], data['samples'])
    audit.require(receipt is not None and receipt['consistent'] and receipt['closed'], 'capture is not closed and consistent')
    topics = receipt['status']['config_topics']
    profile_raw, knowledge_raw = profiles.read_bytes(), knowledge.read_bytes()
    audit.require(coverage.bound_profiles(dict(identity=identity,capture_status=receipt,capture_command=command),profile_raw)
                  is not None, 'profile inventory is not bound')
    coverage.check_chunks(directory, sources, receipt)
    audit.require(digest(knowledge_raw) == deployment['device_data']['data/FootworkCoach/knowledge_pack.json']
                  == command['files']['data/FootworkCoach/knowledge_pack.json'], 'knowledge pack differs from deployment')
    native = {(r['round'],r['source']):r for r in data['frames']}
    audit.require(len(native) == len(data['frames']), 'duplicate native frames')
    program = ['local profile_data='+literal(json.loads(profile_raw)),
               'local curriculum='+literal(json.loads(knowledge_raw)['curriculum']),
               'local topics='+literal(topics),'local probe_path='+literal(str(PROBE.resolve())), LUA]
    samples = data['samples']
    clocks = [(r['round'],r['source']) for r in samples]
    audit.require(bool(samples) and clocks == sorted(set(clocks)), 'ambiguous decision source clock')
    previous_components_checked = 0
    delivery_counts = Counter()
    for index, row in enumerate(samples):
        d, hud = row['decision'], row['hud']
        audit.require(hud['age'] == 0 and hud['frame'] == row['frame'] and hud['right'] == row['players'][side-1]['facing_right']
                      and all(hud.get(k) == d.get(k) for k in ('topic','reason','command','profile_id','motion_id')),
                      'recorded HUD does not bind to decision')
        raw = native.get((row['round'],row['source']))
        audit.require(raw and all(p.get(k) is not None and p[k]==q.get(k) for p,q in zip(row['players'],raw['players'])
                                 for k in match_motion.BINDING), 'native decision fields differ')
        delivery = match_execution.delivery(row)
        audit.require(delivery in ('injected','neutral_passthrough'), 'captured input delivery differs or is unknown')
        delivery_counts[delivery] += 1
        for p,q in zip(row['players'],raw['players']):
            prior = (q.get('qa_motion') or {}).get('pos_old') or {}
            for axis in ('x','y'):
                if p.get('previous_'+axis) is not None and audit.number(prior.get(axis)):
                    # Same recorded fixed-point conversion as Adapter.snapshot.
                    audit.require(p['previous_'+axis] == prior[axis]/6553600.0,'native previous position differs')
                    previous_components_checked += 1
        if index % 250 == 0:
            program.append('do local function batch()')
        s = {k:row[k] for k in ('round','frame','context','players','objects') if k in row}
        # Only delivered decisions bound to an active native frame reach this adapter.
        # Older QA captures did not persist a separate pause-manager bit.
        audit.require(row.get('paused', False) is False and raw.get('paused', False) is False,
                      'paused sample cannot replay a delivered decision')
        s.update(paused=False,build_label=audit.BUILD,segment_key=row['segment'],battle_instance=row['context']['descriptor'],
                 source_frame=row['source'],expected=d)
        program.append('step('+literal(s)+')')
        if index % 250 == 249 or index + 1 == len(samples):
            program.append('end batch() end')
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(package) as archive:
        for name, sha in deployment['product_files'].items():
            member = 'reframework/'+name
            audit.require(digest(archive.read(member)) == sha == command['files'][name], 'deployed Lua differs: '+name)
            archive.extract(member,tmp)
        proc = subprocess.run(['luajit','-joff','-'],input='\n'.join(program),text=True,capture_output=True,cwd=tmp)
        audit.require(proc.returncode == 0,proc.stderr)
    rows = parse_output(proc.stdout,samples,side)
    return dict(id=match_id,build=audit.BUILD,package_sha256=package_sha,deployment_sha256=digest(deployment_raw),
                policy_sha256=deployment['product_files']['autorun/FootworkCoach/match_policy.lua'],
                tool_sha256=digest(Path(__file__).read_bytes()),probe_sha256=digest(PROBE.read_bytes()),
                profile_sha256=digest(profile_raw),knowledge_sha256=digest(knowledge_raw),
                topics=topics,sources=sources,native_manifest=manifest,capture_receipt=dict(file=receipt['file'],sha256=receipt['sha256']),
                replayed_decisions=len(samples),delivery_counts=dict(delivery_counts),
                native_previous_components_checked=previous_components_checked,
                summary=summarize(rows),rows=rows,
                scope='All archived decision/display fields replayed through production Live:deliver with an offline adapter. '
                      'Trace uses production gate line execution and movement upvalues. Independent checks remain visible when an '
                      'earlier policy branch won; failure counts overlap. No counterfactual state or input is sent to the game.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('match_id')
    parser.add_argument('output',type=Path)
    parser.add_argument('--deployment',type=Path,required=True)
    parser.add_argument('--profiles',type=Path,required=True)
    parser.add_argument('--knowledge',type=Path,required=True)
    parser.add_argument('--package',type=Path)
    args = parser.parse_args()
    report = run(args.directory.resolve(),args.match_id,args.deployment,args.profiles,args.knowledge,args.package)
    save(args.output,encode(report).encode())
    print(json.dumps(report['summary'],ensure_ascii=False,indent=2))
