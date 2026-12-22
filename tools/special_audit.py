"""Compare repeated offline input probes, without assuming a hit from an action ID."""
import argparse
import csv
import io
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

if __package__:
    from .special_trials import recipes,roster_commands,ingrid_extensions,pending_roster
    from .archive_io import save,encode
else:
    from special_trials import recipes,roster_commands,ingrid_extensions,pending_roster
    from archive_io import save,encode


def verdict(rows):
    if not rows:
        return '待采集'
    if not all(found for wait,found,signature in rows):
        return '未读到目标动作或结果冲突'
    if {wait for wait,found,signature in rows}!={16,33}:
        return '待复测'
    if len({signature for wait,found,signature in rows})!=1:
        return '轨迹有差异'
    return '两次起点一致'


def run(root):
    out=root/'derived'
    meta=json.loads((out/'motion-index.json').read_bytes())
    db=sqlite3.connect((root/meta['file']).as_uri()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    results=defaultdict(list)
    trace=io.StringIO()
    writer=csv.writer(trace)
    writer.writerow(['试验','操作侧','等待','首选候选','首次按键','候选首次出现帧','该帧实测动作','动作序列','物件首次出现',
                     '己方斗气最大净减少','己方超必杀槽最大净减少','对方累计掉血','接触记录','原始文件','SHA256'])
    for row in db.execute('''SELECT c.*,m.wait,m.file,m.sha FROM commands c JOIN captures m ON c.capture=m.id
                            ORDER BY c.recipe,m.wait,m.sha'''):
        cid,slot,wait=row['capture'],row['slot'],row['wait']
        timeline=db.execute('''SELECT s.*,g.objects FROM samples s JOIN signals g USING(capture,idx,side)
            WHERE capture=? AND idx>=? ORDER BY idx,side''',(cid,wait))
        pairs=list(zip(timeline,timeline,strict=True))
        actor=[pair[slot-1] for pair in pairs]
        actions=[p['action'] for i,p in enumerate(actor) if i and p['action']!=actor[i-1]['action']]
        events=list(db.execute('SELECT idx,target,kind FROM contacts WHERE capture=? ORDER BY idx,target',(cid,)))
        obj=next((p['idx'] for p in actor if p['objects']),None)
        losses=sum(pair[2-slot]['loss'] for pair in pairs)
        spent=[actor[0][k]-min(p[k] for p in actor) for k in ('drive','super')]
        writer.writerow([row['recipe'],slot,wait,row['expected_action'],row['button_idx'],row['observed_idx'],
                         actor[row['observed_idx']-wait]['action'] if row['observed_idx'] is not None else None,
                         encode(actions),obj,*spent,losses,encode([list(e) for e in events]),row['file'],row['sha']])
        # Ignore idle animation cycles. Compare real move transitions, damage and contact timing.
        signature=(tuple(a for a in actions if a>=600),tuple((e[0]-wait,*e[1:]) for e in events),
                   losses,tuple(spent),None if obj is None else obj-wait,
                   None if row['observed_idx'] is None else row['observed_idx']-wait)
        results[row['recipe']].append((wait,row['observed_idx'] is not None,signature))
    db.close()
    roster=json.loads((out/'roster.json').read_bytes())
    planned=recipes()
    planned.update(ingrid_extensions.recipes())
    for cid in roster_commands.purchased_characters(roster):
        planned.update(pending_roster(cid))
    if set(results)-planned.keys():
        raise ValueError('unknown command in archive')
    statuses={name:verdict(results[name]) for name in planned}
    for name,rows in results.items():
        if rows and name.startswith('reference-'):
            statuses[name]='已双测，缺候选编号' if {r[0] for r in rows}=={16,33} else '待复测，缺候选编号'
    report=dict(build=meta['build'],captures=sum(map(len,results.values())),
                matched=sum(found for rows in results.values() for _,found,_ in rows),
                consistent=sum(state=='两次起点一致' for state in statuses.values()),recipes=statuses)
    save(out/'special-audit.csv',trace.getvalue().encode('utf-8-sig'))
    save(out/'special-audit.json',encode(report).encode())
    print({k:v for k,v in report.items() if k!='recipes'})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive.resolve())
