"""Offline numeric viewer data. Run with the build-specific coach-evidence directory."""
import json, sqlite3, sys, zlib
from pathlib import Path

root = Path(sys.argv[1]).resolve()
out = Path(__file__).resolve().parent / 'public' / 'lab'
out.mkdir(parents=True, exist_ok=True)
def save(name, obj):
    (out / (name+'.json')).write_text(json.dumps(obj,separators=(',',':'),ensure_ascii=False))
def db(name):
    return sqlite3.connect((root/name).as_uri()+'?mode=ro&immutable=1', uri=True)

pack=json.loads(Path('../reframework/data/FootworkCoach/knowledge_pack.json').read_text())
chars=pack['curriculum']['characters']
names={int(v['character_id']):v['name'] for v in chars.values() if v['character_id']}
geo=db('geometry-8ca40c7b565ecb66.sqlite3')
native=db('evidence.sqlite3')
assert root.name=='26450656'
durations={(int(f),s,a):json.loads(t).get('MarginFrame') for f,s,a,t in native.execute(
    "select fighter,style,action,timing from native_actions join native_current using(sha) where fighter!='common'")}
data={}
for f,s,a,r,l,h,b in geo.execute("""select fighter,style,action,role,lo,end_exclusive,boxes
    from frames left join shapes on shape=id where fighter!='common' order by lo"""):
    f=int(f)
    boxes=json.loads(b) if b else None
    # The matchup index stores the defender facing left. Normalize both to right.
    if boxes and r=='hurt':
        boxes=[[-x1,-x0,y0,y1] for x0,x1,y0,y1 in boxes]
    act=data.setdefault(f,{}).setdefault(s,{}).setdefault(a,{'end':durations.get((f,s,a)),'hurt':[],'strike':[]})
    act[r].append([l,h,boxes])
meta={}
for c in chars.values():
    f=int(c['character_id'] or 0)
    acts=pack['commands']['characters'].get(str(f),{}).get('actions',{})
    links={}
    for m in c['moves']:
        ids=[int(k) for k,v in c['action_links'].items() if m['id'] in v['moves']]
        if ids:links[m['group']+'/'+m['key']]=ids
    meta[c['name']]=dict(stats=c['stats'],links=links,cmd={k:v.get('classic') for k,v in acts.items()},styles=data.get(f,{}))
save('actors',meta)
matches=[]
for rid,blob in db('ranked/ranked.sqlite3').execute('select replay_id,observations_zlib from ranked_tracks order by replay_id'):
    d=json.loads(zlib.decompress(blob))
    t=d['observations']['timeline']['source']
    ids=[names.get(int(p['source_character_id']),'ID '+str(p['source_character_id'])) for p in sorted(d['identity']['players'],key=lambda p:p['side'])]
    ps=[{k:p[k] for k in ['actions','x','hp','airborne','stun']} for p in sorted(t['players'],key=lambda p:p['player'])]
    if len(ps)!=2 or not all(p['x'] and p['actions'] for p in ps) or not t['rounds']:continue
    assert rid.isalnum() and t['fps']==60
    matches.append([rid,*ids])
    save(rid,dict(rounds=[[r['startFrame'],r['endFrame']] for r in t['rounds']],players=ps))
save('matches',matches)
print(len(data),len(matches))
