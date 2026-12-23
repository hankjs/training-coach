"""Readable coverage report. A tested choice is not a guaranteed counter."""
import csv
import io
from collections import Counter


def table(roster,pack,bounds,effects,whiffs,blocks,defenses):
    stream=io.StringIO()
    w=csv.writer(stream)
    w.writerow(['版本','角色编号','对手','形态','原生动作条目','矩形','站姿实测招式','站姿已测中与不中',
                '蹲姿实测招式','蹲姿已测中与不中','有命中但还缺远端挥空','段数或伤害变化处','其他命中效果变化处',
                '中立课题','差合课题','防后课题','差合收招命中','差合偏晚','差合挥空','防后对照恢复帧',
                '防后对照恢复前命中','防后偏晚','防后挥空','延迟被防配对','已验证确反','延迟挥空配对','采样范围','对空课题','截前冲课题','返 DI 课题'])
    for cid,c in roster['characters'].items():
        if cid=='common':
            continue
        opp=int(cid)
        profiles=[p for p in pack['profiles'] if p['opponent_character']==opp]
        counts=Counter(p['topic'] for p in profiles)
        measurements=[r for r in bounds['rows'] if r['opponent']==opp]
        changes=Counter('damage' if 'damage' in r['changed'] else 'other' for r in effects['transitions']
                        if r['opponent']==opp and r['kind']=='effect')
        responses=Counter(r['result'] for r in whiffs['trials'] if r['opponent']==opp)
        guard=Counter(r['result'] for r in blocks['trials'] if r['opponent']==opp)
        windows=sorted({r['exit_frame'] for r in blocks['trials'] if r['opponent']==opp and
                        r['result']=='control' and r['exit_frame'] is not None})
        pairs=sum(any(p['id']==r['profile'] for p in profiles) for r in defenses['pairs'])
        misses=sum(any(p['id']==r['profile'] for p in profiles) for r in defenses.get('misses',[]))
        def moves(poses,bracketed=False):
            return len({x['move'] for x in measurements if x['target'] in poses and
                        (not bracketed or x['status']=='bracketed')})
        need=sorted({f"{x['move']} (对方动作 {x['target']})" for x in measurements if x['status']=='need_miss'})
        w.writerow([roster['build'],cid,c['name'],len(c['style_actions']),sum(c['style_actions'].values()),c['rects'],
                    moves((1,2,3)),moves((1,2,3),True),moves((4,)),moves((4,),True),' / '.join(need),
                    changes['damage'],changes['other'],counts['spacing'],counts['whiff'],counts['punish'],
                    responses['recovery_hit'],responses['late_hit'],responses['miss'],' / '.join(map(str,windows)),
                    guard['early'],guard['late'],guard['miss'],pairs,sum(p.get('counter_verified') is True for p in profiles),misses,
                    '1P 现代英格丽德朝右，2P 经典。空白为未测或未知。差合和防后仅对应已测扫腿与指定动作帧',counts['air'],counts['dash'],counts['impact']])
    return stream.getvalue().encode('utf-8-sig')
