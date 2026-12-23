"""Verify local evidence and replay identities after rebuilding a private lesson pack."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

if __package__:
    from .evidence_store import save, encode
else:
    from evidence_store import save, encode


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_replay(name, data, digest, profile_ids, raw):
    require(data['pack_sha256']==digest, f'{name} replay uses a different lesson pack')
    if name=='cancel':
        sources=list(data['sources'])
    elif name=='adviser':
        sources=[]
        for row in data['records']:
            if row['offered']:
                require(row['hit'] and row['profile'] in profile_ids,'unsupported spacing offer')
            sources.append(row['sha256'])
    else:
        sources=[]
        for row in data['rows']:
            require(row['expected']==row['actual'],f'{name} replay mismatch')
            require(row['actual']=='-' or row['actual'] in profile_ids,f'{name} unknown profile')
            sources.append(row['sha256'])
    require(sources and set(sources)<=raw and len(sources)==len(set(sources)),f'{name} missing or repeated source')
    return len(sources)


def audit(root):
    folder=root/'derived'
    def read(name):
        return json.loads((folder/(name+'.json')).read_bytes())
    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    roster=read('roster')
    build=roster['build']
    require(roster['common'] and not roster['missing'] and not roster['errors'],'native roster incomplete')
    raw={p.name:sha(p) for p in (root/'raw').glob('*.json')}
    for char in roster['characters'].values():
        for file,digest in char['sources'].items():
            require(raw.get(file)==digest,f'native export changed: {file}')
    private=read('lesson_profiles')
    digest=sha(folder/'lesson_profiles.json')
    profiles=private['profiles']
    ids={r['id'] for r in profiles}
    require(len(ids)==len(profiles) and all(p['build']==build for p in profiles),'duplicate lesson or wrong build')
    sources=set(raw.values())
    replay={name:check_replay(name,read(name+'-replay'),digest,ids,sources)
            for name in ('adviser','block','whiff')}
    if private.get('cancels'):
        replay['cancel']=check_replay('cancel',read('cancel-replay'),digest,ids,
                                     {sha(p) for p in (root/'cancels').glob('*.json')})
    for name,topics in [('impact',{'impact'}),('approach',{'air','dash'})]:
        group={p['id'] for p in profiles if p['topic'] in topics}
        if not group:
            continue
        record=read(name+'-replay')
        replay[name]=check_replay(name,record,digest,group,sources)
        trials=read(name+'-trials')
        require(set(trials['accepted'])==group,name+' profiles')
        seen={r['sha256'] for r in trials['trials']}
        require(seen=={r['sha256'] for r in record['rows']},name+' incomplete replay')
        for row in trials['trials']:
            require(raw.get(row['file'])==row['sha256'],name+' capture changed')
        for key,hashes in trials['accepted'].items():
            require(len(set(hashes))>=3 and set(hashes)<=seen,name+' missing repeats')
            require(all(x['actual']==key for x in record['rows'] if x['sha256'] in hashes),name+' misplaced offer')
    defense=read('defense-trials')
    for row in defense['trials']:
        require(raw.get(row['file'])==row['sha256'],'defense capture changed')
    for pair in defense['pairs']+defense.get('misses',[]):
        require(pair['profile'] in ids and len(set(pair['waits']))>=3,'unbound guard comparison')
        require(set(pair['immediate']+pair['delayed'])<=sources,'missing guard capture')
    observed=read('hit-effects')['observations']
    neutral=[s for r in observed for s in r['sources']]
    require(len(neutral)==len(set(neutral))==replay['adviser'] and
            set(neutral)=={r['sha256'] for r in read('adviser-replay')['records']},'neutral source mismatch')
    coverage={}
    for cid,c in roster['characters'].items():
        if cid=='common':
            continue
        group=[p for p in profiles if p['opponent_character']==int(cid)]
        coverage[c['name']]=dict(profiles=dict(Counter(p['topic'] for p in group)),
            delay_controls=sum('delayed_guard' in p or 'delay_test' in p for p in group))
    return dict(build=build,pack_sha256=digest,raw_files=len(raw),replays=replay,coverage=coverage,
                scope='Local archive integrity and in-sample checks only. No release or guaranteed counter certification.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    root=parser.parse_args().archive
    report=audit(root)
    save(root/'derived'/'lesson-audit.json',(encode(report)+'\n').encode())
    print(report['pack_sha256'],report['replays'],len(report['coverage']))
