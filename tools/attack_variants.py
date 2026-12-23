"""Read-only native hit keys. Frame matches are candidates, never damage attribution."""
import csv
import io
from collections import defaultdict
from itertools import combinations


class Index:
    def __init__(self):
        self.rows=[]
        self.shapes={}
        self.by_action=defaultdict(list)

    def add(self,cid,sha,record):
        rects={r['rect_id']:r for r in record.get('rects') or [] if r['rect_list_id']==0}
        for a in record.get('actions') or []:
            action=a['action_id']
            for key in a.get('keys') or []:
                if key['type']!='AttackCollisionKey':
                    continue
                f=key['fields_raw']
                if f.get('CollisionType')!=0 or f.get('AttackDataListIndex',-1)<0:
                    continue
                row=(str(cid),record['fab_style_id'],action,key['start_frame'],key['end_frame'],
                     f.get('HitID'),f['AttackDataListIndex'],f.get('Condition'),f.get('KindFlag'),
                     f.get('GuardBit'),' / '.join(map(str,f.get('BoxList') or [])),
                     (f.get('RootOffset') or {}).get('X'),(f.get('RootOffset') or {}).get('Y'),sha)
                self.shapes[row]=self.geometry(f,rects)
                self.rows.append(row)
                self.by_action[row[:3]].append(row)

    @staticmethod
    def geometry(fields,rects):
        boxes=set()
        offset=fields.get('RootOffset')
        if not offset or any(offset.get(k) is None for k in ('X','Y')) or not fields.get('BoxList'):
            return None
        for number in fields['BoxList']:
            rect=rects.get(number)
            if not rect or min(rect['SizeX'],rect['SizeY'])<=0:
                return None
            x=offset['X']+rect['OffsetX']
            y=offset['Y']+rect['OffsetY']
            boxes.add((x-rect['SizeX'],x+rect['SizeX'],y-rect['SizeY'],y+rect['SizeY']))
        return tuple(sorted(boxes))

    def review(self,roster,commands=None):
        # Same HitID at overlapping frames is only a lead. Separate flags
        # and conditions can prevent either key from ever being selected.
        buf=io.StringIO()
        w=csv.writer(buf)
        w.writerow(['版本','角色','形态','动作','HitID','重叠首帧','结束帧（不含）','攻击数据A','攻击数据B',
                    '矩形A','矩形B','局部右缘A（原始）','局部右缘B（原始）','矩形对比','条件A','条件B',
                    '类别A','类别B','原始SHA256','经典（候选）','现代（候选）'])
        for (cid,style,action),keys in sorted(self.by_action.items()):
            character=(commands or {}).get("characters",{}).get(cid,{})
            command=character.get("actions",{}).get(str(action),{})
            for a,b in combinations(dict.fromkeys(keys),2):
                start,end=max(a[3],b[3]),min(a[4],b[4])
                if a[5] is None or a[5]!=b[5] or a[6]==b[6] or start>=end:
                    continue
                x,y=self.shapes[a],self.shapes[b]
                label='缺框' if not x or not y else '框相同' if x==y else '框不同，待实测'
                w.writerow([roster['build'],roster['characters'][cid]['name'],style,action,a[5],start,end,
                            a[6],b[6],a[10],b[10],max(t[1] for t in x) if x else None,
                            max(t[1] for t in y) if y else None,label,a[7],b[7],a[8],b[8],a[-1],
                            command.get('classic'),command.get('modern')])
        return buf.getvalue().encode('utf-8-sig')

    def candidates(self,cid,style,action,frame):
        rows=self.by_action.get((str(cid),style,action),())
        return sorted({(r[5],r[6]) for r in rows if r[7]==0 and r[5] is not None
                       and frame is not None and r[3]<=frame<r[4]})

    def tables(self,roster,effects):
        keys,events=io.StringIO(),io.StringIO()
        w=csv.writer(keys)
        w.writerow(['版本','角色','角色编号','形态','动作','开始帧','暂定结束帧（不含）','HitID','攻击数据编号',
                    '条件','类别标志','防御标志','矩形编号','根偏移X','根偏移Y','原始SHA256'])
        for r in self.rows:
            w.writerow([roster['build'],roster['characters'][r[0]]['name'],*r])
        w=csv.writer(events)
        w.writerow(['版本','对手','对手动作','起手距离','出招','扣血序号','实际动作','动作帧','输入后帧','扣血',
                    '受击动作','我方停顿','对手停顿','对手硬直','形态0同帧候选（HitID/攻击数据编号）',
                    '候选数','重复数','实测SHA256'])
        for s in effects['observations']:
            for i,e in enumerate(s['events'],1):
                variants=self.candidates(32,0,e['action'],e['active_frame'])
                w.writerow([roster['build'],roster['characters'][str(s['opponent'])]['name'],s['target_action'],
                            s['distance'],s['move'],i,e['action'],e['active_frame'],e['elapsed'],e['damage'],
                            e['target_action'],e['own_hitstop'],e['hitstop'],e['hitstun'],
                            ' | '.join(f'{h}/{a}' for h,a in variants),len(variants),len(s['sources']),'|'.join(s['sources'])])
        return keys.getvalue().encode('utf-8-sig'),events.getvalue().encode('utf-8-sig')
