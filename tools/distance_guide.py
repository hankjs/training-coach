"""Offline browser for the measured endpoints, separate from executable lessons."""
import argparse
import csv
import io
import html
import json
from pathlib import Path


def excludes_crouch(items):
    return bool(items) and all(any(str(note).strip().lower().rstrip('.')=='cannot hit crouching opponents'
                                for note in item['source'].get('extraInfo') or []) for item in items)


def library(table):
    if not table:
        return ''
    rows=list(csv.DictReader(io.StringIO(table.decode('utf-8-sig'))))
    if not rows:
        return ''
    def esc(s):
        return html.escape(s or '',quote=True)
    def choices(values,default=None):
        return ''.join(f'<option{" selected" if name==default else ""}>{esc(name)}</option>'
                       for name in sorted(values))
    fighters={r['角色'] for r in rows}
    tags={t for r in rows for t in r['待核对条件（关键词）'].split('、') if t}
    fields=['角色','招式','经典输入','现代输入','待核对条件（关键词）','伤害','有效帧',
            '资料射程','命中有利','格挡有利','取消说明','来源备注摘录','关联动作']
    header=''.join('<th>'+esc(k)+'</th>' for k in fields)
    parts=[]
    for row in rows:
        cells=''.join('<td>'+esc(row[k])+'</td>' for k in fields)
        parts.append('<tr>'+cells+'</tr>')
    return f"""<h2>全角色招式参考</h2>
    <aside>FAT 版本 {esc(rows[0]['FAT 版本'])} · {len(fighters)} 人 · {len(rows)} 条。关键词用于找线索，空白表示该项无资料。参考射程不能直接代入上表。</aside>
    <form onsubmit="return false"><label>角色<select id="fighter"><option value="">全部角色</option>{choices(fighters,'Ingrid')}</select></label>
    <label>资料条件<select id="tag"><option value="">全部条件</option>{choices(tags)}</select></label>
    <label>搜索招式、输入或备注<input id="query" type="search" placeholder="例如 Stand HK"></label></form>
    <p id="matches" aria-live="polite"></p>
    <section><table id="library"><thead><tr>{header}</tr></thead><tbody>{''.join(parts)}</tbody></table></section>"""


def impacts(audit,roster=None):
    if not audit or not audit['trials']:
        return ''
    from collections import Counter
    groups=Counter()
    for row in audit['trials']:
        own=tuple(tuple(x) for x in row['own_losses'])
        other=tuple((x['elapsed'],x['damage']) for x in row['events'])
        cid=str(row.get('opponent',10))
        name=(roster or {}).get('characters',{}).get(cid,{}).get('name',cid)
        groups[name,row['distance'],row['own'],row['outcome'],own,other,row['frames']]+=1
    parts=[]
    for (name,distance,pose,result,own,other,frames),count in sorted(groups.items()):
        def losses(events):
            return ' / '.join(f'{amount}（第 {elapsed} 帧）' for elapsed,amount in events) or '—'
        values=[name,f'{distance:.4f}',pose,result,losses(own),losses(other),frames,count]
        parts.append('<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in values)+'</tr>')
    return """<h2>返 DI · 现代英格丽德对经典操作</h2>
    <aside>双方满血满斗气，对方 DI 第 0 帧立即返 DI。计时包含停顿。没有扣血且仍在动作中的记录保留为未确认。</aside>
    <section><table><thead><tr><th>对手</th><th>起手距离</th><th>我方起手</th><th>结果</th><th>我方损失</th>
    <th>对手损失</th><th>记录帧数</th><th>样本</th></tr></thead><tbody>"""+''.join(parts)+'</tbody></table></section>'


def approaches(audit,roster):
    if not audit or not audit['trials']:
        return ''
    from collections import Counter
    groups=Counter()
    confirmed={sha for group in audit['accepted'].values() for sha in group}
    for r in audit['trials']:
        name=roster['characters'][str(r['opponent'])]['name']
        events=tuple((event['elapsed'],event['damage'],event['height']) for event in r['events'])
        groups[name,r['kind'],r['distance'],r['own'],r['command'],r['lag'],r['outcome'],events,r['sha256'] in confirmed]+=1
    parts=[]
    for (name,kind,distance,own,cmd,lag,outcome,events,accepted),count in sorted(groups.items()):
        damage=' / '.join(f'{hit}（{elapsed}F，高度 {height:.3f}）' for elapsed,hit,height in events)
        fields=[name,'空跳' if kind=='air' else '普通前冲',f'{distance:.5f}',own,cmd,lag,outcome,
                damage or '—','已收录' if accepted else '观察',count]
        parts.append('<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in fields)+'</tr>')
    return """<h2>对空与截前冲 · 现代英格丽德对经典操作</h2>
    <aside>距离取提示帧。等待 0 帧表示下一拍输入。空跳不出招，普通前冲不含绿冲。落地或前冲结束后命中单独统计。</aside>
    <section><table><thead><tr><th>对手</th><th>接近</th><th>距离</th><th>我方起手</th><th>指令</th>
    <th>等待帧</th><th>结果</th><th>分段伤害</th><th>课题</th><th>样本</th></tr></thead><tbody>"""+''.join(parts)+'</tbody></table></section>'


def render(roster,effects,references=None,impact=None,approach=None):
    rows=effects['observations']
    def esc(value):
        return html.escape(str(value),quote=True)
    def select(name,label,choices,default):
        options=''.join(f'<option value="{esc(key)}"{" selected" if key==default else ""}>{esc(text)}</option>'
                        for key,text in choices)
        return f'<label>{label}<select id="{name}">{options}</select></label>'
    opponents=sorted({(r['opponent'],roster['characters'][str(r['opponent'])]['name']) for r in rows},
                     key=lambda x:x[1])
    commands=sorted({(r['move'],str(r['move'])+' · '+r['command']) for r in rows})
    poses=sorted({r['target_action'] for r in rows})
    controls=select('opponent','对手',[('', '全部已测对手')]+opponents,10)
    controls+=select('move','英格丽德动作',commands,618)
    controls+=select('pose','对手动作',[('', '全部已测姿态')]+[(p,('蹲姿' if p==4 else '站姿')+f' · {p}') for p in poses],'')
    labels={'damage':'段数或伤害','contact':'命中与挥空','timing':'命中时间','reaction':'受击或停顿'}
    controls+=select('change','只看变化两端',[('', '全部实测位置'),*labels.items()],'')
    marks={}
    for t in effects.get('transitions',[]):
        kind='contact' if t['kind']=='contact' else ('damage' if 'damage' in t['changed'] else
             'timing' if t['changed']==['elapsed'] else 'reaction')
        for side in ('a','b'):
            for sha in t['samples_'+side]:
                marks.setdefault(sha,set()).add(kind)
    parts=[]
    for r in sorted(rows,key=lambda r:(r['move'],r['opponent'],r['target_action'],r['own'],r['distance'])):
        events=r['events']
        def field(key):
            return ' / '.join(str(e[key]) for e in events) or '—'
        n=len(set(r['sources']))
        name=roster['characters'][str(r['opponent'])]['name']
        loss='+'.join(str(e['damage']) for e in events) or '挥空'
        tags=set().union(*(marks.get(sha,set()) for sha in r['sources']))
        changes='、'.join(v for k,v in labels.items() if k in tags) or '—'
        values=[name,r['command'],r['target_action'],r['own'],f"{r['distance']:.4f}",loss,changes,field('elapsed'),field('active_frame'),
                field('target_action'),field('hitstun'),field('own_hitstop'),field('hitstop'),n]
        style='few' if n<3 else 'multi' if len(events)>1 else 'one' if events else 'miss'
        cells=''.join('<td>'+esc(v)+'</td>' for v in values)
        parts.append(f'<tr class="{style}" data-opponent="{int(r["opponent"])}" data-move="{int(r["move"])}" '
                     f'data-change="{" ".join(sorted(tags))}" data-pose="{int(r["target_action"])}" title="{esc(r["distance"])}">{cells}</tr>')
    refs=[]
    for move,items in effects['reference'].items():
        for item in items:
            data=item['source']
            text=' · '.join(str(v) for v in [item['key'],data.get('dmg'),data.get('hcWinNotes')] if v)
            if excludes_crouch(items):
                text+=' · 资料注明打不到蹲姿'
            refs.append(f'<span data-move="{int(move)}">{esc(text)}</span>')
    return ('''<!doctype html><html lang="zh-Hans"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>英格丽德 · 距离实测</title>
<style>
*{box-sizing:border-box}body{font:15px/1.6 system-ui,sans-serif;color:#182738;background:#f4f6f7;margin:0}
main{max-width:1260px;margin:auto;padding:3vw}h1{font-size:clamp(24px,3vw,36px);margin:5px 0}
header{font-size:13px;letter-spacing:.06em;color:#466376}form{display:flex;gap:14px;flex-wrap:wrap;margin:18px 0}
label{font-size:13px;color:#35536a;flex:1;min-width:165px}select,input{box-sizing:border-box;display:block;font:inherit;font-size:16px;width:100%;background:white;color:#142c40;padding:10px;border:1px solid #adc0c9;border-radius:5px}
section{overflow:auto;max-height:57vh;border:1px solid #dce4e9;background:white}
table{border-collapse:collapse;font-variant-numeric:tabular-nums;min-width:100%;white-space:nowrap}
th{background:#193549;color:white;font-size:13px;position:sticky;top:0}td,th{padding:9px 12px;text-align:right;border-bottom:1px solid #e5ebee}
td:first-child,th:first-child{text-align:left}tr:hover{background:#eaf2ff}td:nth-child(6){font-weight:bold}
.multi td:nth-child(6){background:#d9f4eb;color:#005844}.one td:nth-child(6){color:#2459a1}.miss{color:#667585}.few td:last-child{background:#fff2d2}
aside{margin:10px 0;color:#405a6d;font-size:14px}span{margin-left:10px}#count{font-weight:600;color:#183853}
#library td{text-align:left}#library td:nth-child(11),#library td:nth-child(12){white-space:normal;min-width:260px}
#library td:nth-child(2){font-weight:600}h2{margin-top:2em}
</style><main><header>本机离线训练　/　'''+esc(roster['build'])+'''</header>
<h1>英格丽德 · 距离实测</h1>
1P 现代朝右，对手为 2P 经典。按同一起手和姿态由近到远比较。每行只代表实测位置，行间不插值。
<form>'''+controls+'''</form>
<aside>FAT 参考'''+''.join(refs)+'''</aside>
<p id="count" aria-live="polite"></p>
<section><table id="points"><thead><tr>'''+''.join('<th>'+h+'</th>' for h in
    ['对手','出招','对手动作','我方起手','起手距离','逐段扣血','相邻变化','输入后帧','动作帧','受击动作','受击硬直','我方停顿','对方停顿','样本'])+'''</tr></thead>
<tbody>'''+''.join(parts)+'''</tbody></table></section>
<aside>变化筛选保留相邻实测点的两端，每端至少三份同结果样本。距离保留四位小数，悬停可看原值。绿色为多次扣血，蓝色为一次，黄色样本数表示不足三次。
同一距离多行可能代表结果冲突，不能当作稳定边界。扣血不证明真连或确反。</aside>
<aside>可查 hit-effects.csv 的原始哈希、hit-variants.csv 的攻击判定候选，以及 cancel-windows.csv 的实测取消输入。</aside>
'''+approaches(approach,roster)+impacts(impact,roster)+library(references)+'''</main><script>
const filters=Array.from(document.querySelectorAll('form:first-of-type select'))
function apply(){
 let n=0
 for(const r of document.querySelectorAll('#points tbody tr,aside span')){
  r.hidden=filters.some(f=>f.value && f.id in r.dataset && (f.id==='change' ? !r.dataset.change.split(' ').includes(f.value) : f.value!==r.dataset[f.id]))
  if(!r.hidden && r.tagName==='TR')n++
 }
 document.getElementById('count').textContent=n?n+' 条实测结果':'这个组合尚未采样，不能推断为挥空'
}
for(const f of filters)f.addEventListener('change',apply)
apply()
if(document.getElementById('library')){
 const [fighter,tag,query]=['fighter','tag','query'].map(id=>document.getElementById(id))
 const rows=Array.from(document.querySelectorAll('#library tbody tr'),r=>({
  el:r, name:r.cells[0].textContent, tags:r.cells[4].textContent.split('、'),
  text:Array.from(r.cells,c=>c.textContent).join(' ').toLowerCase()
 }))
 function search(){
  const key=query.value.trim().toLowerCase()
  let count=0
  for(const r of rows){
   r.el.hidden=Boolean((fighter.value && r.name!==fighter.value)||(tag.value && !r.tags.includes(tag.value))||!r.text.includes(key))
   if(!r.el.hidden)count++
  }
  document.getElementById('matches').textContent=count+' 条资料'
 }
 for(const f of [fighter,tag,query])f.addEventListener('input',search)
 search()
}
</script></html>''').encode('utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    out=parser.parse_args().archive/'derived'
    di=out/'impact-trials.json'
    app=out/'approach-trials.json'
    (out/'distance-guide.html').write_bytes(render(json.loads((out/'roster.json').read_bytes()),
                                                  json.loads((out/'hit-effects.json').read_bytes()),
                                                  (out/'roster-effect-references.csv').read_bytes(),
                                                  json.loads(di.read_bytes()) if di.exists() else None,
                                                  json.loads(app.read_bytes()) if app.exists() else None))
