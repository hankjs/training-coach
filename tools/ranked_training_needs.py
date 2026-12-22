"""Read audited ranked clips for sampling priorities, never as native timing/input evidence."""
import argparse
from collections import Counter,defaultdict
from contextlib import closing
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3

from .official_frames import _safe_cell
from .training_batch import DEFAULT
from .cpu_match_audit import require

REQUESTS={
    'normal':'方向与姿态、打击框与受击框轨迹、实际按键及动作号',
    'special':'本体与飞行道具分开跟踪，逐帧位置、速度与框体',
    'super':'资源前置、演出冻结、抓取和换边、分段动作号',
    'drive_rush':'冲刺入口、取消来源、逐帧位移、停下与后续出招位置',
    'drive_parry':'普通与精确格挡的实际接触位置、资源和可接动作',
    'jump':'离地、顶点、换边、落地位置与空中攻击框',
    'dash':'前冲轨迹、碰撞推挤、停止位置',
    'backdash':'后撤轨迹、无敌状态和受击框变化',
    'throw':'近身与边缘距离、投技范围、受投状态、换边和倒地位置',
    'throw_tech':'双方输入、拆投触发与分离位置',
    'drive_reversal':'防御或起身入口、资源与击退距离',
    'drive_impact':'吸收段数、墙距、墙崩或反击状态',
}
FLAGS=('airborne','cornered','burnout')
UNKNOWN='未知'
OPTION_COLUMNS=('ID','角色','操作','角色侧','起点','场景','自身版边','对方版边','自身燃尽','对方燃尽',
                '来源投距内','来源选择','来源选择动作号','样本','对局','来源结果分布','示例对局',
                '来源接触位置','片段锚点','来源场景索引')


def source_label(value):
    return value if isinstance(value,str) and value.strip() else UNKNOWN


def source_number(value):
    return value if type(value) is int and value>=0 else UNKNOWN


def source_flag(value):
    return '是' if value is True else '否' if value is False else UNKNOWN


def context_flag(clip,side,flag):
    """Require agreement of the source scenario flag and its anchor interval.

    The scenario context arrays are indexed by P1/P2. The audited clip gives
    source intervals at the decision anchor. A missing field or disagreement
    is unknown; nothing at contact/end or a later state is used to fill it.
    """
    anchor=clip.get('anchor_capture_frame')
    context=clip['source'].get('context')
    if type(anchor) is not int or not isinstance(context,dict):
        return UNKNOWN
    values=context.get(flag)
    if not isinstance(values,list) or len(values)!=2 or type(values[side-1]) is not bool:
        return UNKNOWN
    tracks=clip.get('states_at_capture_frames')
    track=tracks.get(str(side)) if isinstance(tracks,dict) else None
    state=track.get(str(anchor)) if isinstance(track,dict) else None
    if not isinstance(state,dict):
        return UNKNOWN
    spans=state.get(flag)
    if not isinstance(spans,list) or any(not isinstance(span,list) or len(span)<2
            or any(type(v) is not int for v in span[:2]) or not span[0]<=anchor<=span[1]
            for span in spans):
        return UNKNOWN
    return source_flag(values[side-1]) if values[side-1]==bool(spans) else UNKNOWN


def option_key(clip,actor,role,option):
    src=clip['source']
    side=src[role]
    move=option.get('move')
    # src.move names the previous contact move. Only the selected role's
    # option.move belongs to this option. Never derive either field from the
    # future outcome, pattern, opposite role or the selected raw action ID.
    return (*actor,role,src['origin'],source_label(src.get('class')),
            context_flag(clip,side,'cornered'),context_flag(clip,3-side,'cornered'),
            context_flag(clip,side,'burnout'),context_flag(clip,3-side,'burnout'),
            source_flag(src.get('inThrowRange')),source_label(option.get('option')),
            move if type(move) is int and move>0 else UNKNOWN)


def option_report(roster,players,groups,games,examples,classes):
    rows=[]
    totals=defaultdict(Counter)
    covered_games=defaultdict(set)
    choices=defaultdict(set)
    contexts=defaultdict(set)
    assigned=Counter(players.values())
    assigned_games=defaultdict(set)
    for (ident,_),actor in players.items():
        assigned_games[actor].add(ident)
    for key,outcomes in sorted(groups.items(),key=lambda item:(-sum(item[1].values()),str(item[0]))):
        cid,style,role,origin,group,*conditions,option,move=key
        n=sum(outcomes.values())
        replay,contact,anchor,index=examples[key]
        rows.append(dict(zip(OPTION_COLUMNS,(cid,roster[cid],style,role,origin,group,*conditions,
                         option,move,n,len(games[key]),json.dumps(outcomes,ensure_ascii=False,sort_keys=True),
                         replay,contact,anchor,index))))
        for scope in (key[:5],(cid,style,'全部','全部','全部')):
            totals[scope]['samples']+=n
            totals[scope]['groups']+=1
            totals[scope]['known_option']+=n*(option!=UNKNOWN)
            totals[scope]['known_move']+=n*(move!=UNKNOWN)
            totals[scope]['known_outcome']+=n-outcomes[UNKNOWN]
            if UNKNOWN not in conditions:
                totals[scope]['known_context']+=n
                contexts[scope].add((role,origin,group,*conditions))
                if option!=UNKNOWN:
                    totals[scope]['known_context_option']+=n
            covered_games[scope].update(games[key])
            if option!=UNKNOWN:
                choices[scope].add(option)
    coverage=[]
    for cid in sorted(roster):
        for style in ('classic','modern'):
            scopes=[('全部','全部','全部')]+[(role,origin,group) for role in ('attacker','defender')
                                             for origin,group in sorted(classes)]
            for role,origin,group in scopes:
                actor=(cid,style)
                key=(*actor,role,origin,group)
                counts=totals[key]
                coverage.append(dict(ID=cid,角色=roster[cid],操作=style,角色侧=role,起点=origin,场景=group,
                                     已验证阵营侧=assigned[actor],已验证对局=len(assigned_games[actor]),
                                     样本=counts['samples'],对局=len(covered_games[key]),
                                     来源选择分组=counts['groups'],来源选择种类=len(choices[key]),
                                     选择已知=counts['known_option'],动作号已知=counts['known_move'],
                                     结果已知=counts['known_outcome'],全部状态明确=counts['known_context'],
                                     全部状态及选择明确=counts['known_context_option'],
                                     明确状态组合=len(contexts[key])))
    return rows,coverage


def priorities(root,roster):
    audit=json.loads((root/'decision-audit.json').read_bytes())
    require(audit['schema']=='footwork-coach.ranked-decisions.v1','unexpected audit schema')
    name='decision-clips-'+audit['clip_sha256'][:16]+'.jsonl.gz'
    require(name==audit['clip_file'],'wrong clip filename')
    raw=(root/name).read_bytes()
    require(hashlib.sha256(raw).hexdigest()==audit['clip_sha256'],'clip digest mismatch')
    replays={r['replay_id']:r for r in audit['replays']}
    require(len(replays)==len(audit['replays'])==audit['track_count'],'replay count differs')
    players={}
    with closing(sqlite3.connect((root/'controls.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for ident,side,char,cid,style,sha,track in db.execute(
                'SELECT replay_id,side,character,source_character_id,source_mode,source_sha,payload_sha '
                'FROM control_sides JOIN control_replays USING(replay_id) WHERE qualified=1 AND cohort_side_verified=1'):
            r=replays[ident]
            require(sha==r['source_sha256'] and track==r['track_sha256'] and style in ('classic','modern')
                    and roster[cid].lower()==char and any(a['side']==side and a['character']==char for a in r['assignments']),
                    'ranked sources differ, refresh both indexes')
            players[ident,side]=(cid,style)
    require(set(players)=={(i,a['side']) for i,r in replays.items() for a in r['assignments'] if a['side'] in (1,2)},
            'incomplete control side assignments')
    count=Counter()
    events=defaultdict(list)
    indexes=set()
    states=defaultdict(Counter)
    games=defaultdict(set)
    actions=Counter()
    encounters=Counter()
    encounter_examples={}
    option_outcomes=defaultdict(Counter)
    option_examples={}
    option_games=defaultdict(set)
    option_classes=set()
    scenario_indexes=set()
    resolved_encounters=0
    examples={}
    for line in gzip.GzipFile(fileobj=io.BytesIO(raw)):
        clip=json.loads(line)
        ident=clip['replay_id']
        r=replays[ident]
        require(all(clip[k]==r[k] for k in ('source_sha256','track_sha256')),'clip source mismatch')
        kind=clip['kind']
        count[kind]+=1
        if kind.startswith('scenario_'):
            src=clip['source']
            require(kind=='scenario_'+src['origin'] and {src['attacker'],src['defender']}=={1,2},
                    'scenario binding differs')
            if 'source_index' in clip:
                index=ident,clip['source_index']
                require(type(index[1]) is int and index[1]>=0 and index not in scenario_indexes,
                        'duplicate or invalid ranked scenario')
                scenario_indexes.add(index)
            if 'frame' in src:
                require(src['frame']==clip.get('anchor_capture_frame') and src.get('round')==clip.get('round'),
                        'scenario anchor binding differs')
            option_classes.add((src['origin'],source_label(src.get('class'))))
            included=False
            for role in ('attacker','defender'):
                side=src[role]
                if (ident,side) not in players:
                    continue
                included=True
                cid,style=players[ident,side]
                option=src.get(role+'Option')
                if not isinstance(option,dict):
                    option={}
                key=(cid,style,role,src['origin'],src.get('class'),src.get('pattern'),option.get('option'),
                     option.get('meaty'),option.get('invincible'))
                encounters[key]+=1
                encounter_examples.setdefault(key,(ident,src.get('contactFrame'),clip.get('anchor_capture_frame')))
                option_group=option_key(clip,(cid,style),role,option)
                outcome=src.get('outcome')
                outcome=source_label(outcome.get('outcome')) if isinstance(outcome,dict) else UNKNOWN
                option_outcomes[option_group][outcome]+=1
                option_games[option_group].add(ident)
                option_examples.setdefault(option_group,(ident,source_number(src.get('contactFrame')),
                    source_number(clip.get('anchor_capture_frame')),source_number(clip.get('source_index'))))
            resolved_encounters+=int(included)
        if not kind.startswith('action_'):
            continue
        index=(ident,clip['source_index'])
        require(index not in indexes,'duplicate ranked action')
        indexes.add(index)
        side=clip['actor_side']
        actor=players[ident,side]
        src=clip['source']
        tick=clip['anchor_capture_frame']
        move=src['mechanic']
        require(src['player']==side and kind=='action_'+move and src['round']==clip['round']
                and tick==src['frame']+r['source_first_round_capture_frame'],'action binding differs')
        at=[clip['states_at_capture_frames'][str(i)][str(tick)] for i in (side,3-side)]
        require(at[0]['actions'][1]==src['actionId'],'source action differs')
        key=(*actor,move)
        for k in [key,(*actor,'all'),(0,'all',move)]:
            states[k]['events']+=1
            games[k].add(ident)
            for who,state in zip(('self','foe'),at):
                for flag in FLAGS:
                    if state[flag]:
                        states[k][who+'_'+flag]+=1
        action=(*key,src['actionId'],src.get('label') or '',src.get('labelConfidence') or '')
        actions[action]+=1
        examples.setdefault(action,(ident,tick))
        events[ident,clip['round'],side].append((tick,move,src['actionId']))
    require(dict(count)=={k[6:]:v for k,v in audit['counts'].items() if k.startswith('clips_')},'clip counts differ')
    pairs=Counter()
    for (ident,_,side),seq in events.items():
        seq.sort()
        bins=Counter(x[0] for x in seq)
        for (first,a,_),(second,b,_) in zip(seq,seq[1:]):
            # Neighbouring selected source events, not a cancel or true combo.
            if 0<second-first<=60 and bins[first]==bins[second]==1:
                pairs[(*players[ident,side],a,b)]+=1
                pairs[(0,'all',a,b)]+=1
    for cid in roster:
        for style in ('classic','modern'):
            states[cid,style,'all']['events']+=0
    report=[]
    for key,v in sorted(states.items()):
        cid,style,move=key
        report.append(dict(ID=cid,角色=roster.get(cid,'全部'),操作=style,来源动作=move,事件=v['events'],
                           对局=len(games[key]),自身空中=v['self_airborne'],对方空中=v['foe_airborne'],
                           自身版边=v['self_cornered'],对方版边=v['foe_cornered'],自身燃尽=v['self_burnout'],
                           对方燃尽=v['foe_burnout'],建议采集=REQUESTS.get(move,'')))
    labels=[]
    for key,n in actions.most_common():
        cid,style,move,action,label,confidence=key
        replay,tick=examples[key]
        labels.append(dict(ID=cid,角色=roster[cid],操作=style,来源类型=move,来源动作号=action,来源标注=label,
                           标注置信=confidence,事件=n,示例对局=replay,来源位置=tick))
    transitions=[dict(ID=cid,角色=roster.get(cid,'全部'),操作=s,前项=a,后项=b,相邻次数=n)
                 for (cid,s,a,b),n in pairs.most_common()]
    situations=[]
    for key,n in encounters.most_common():
        cid,style,role,origin,group,pattern,option,meaty,invincible=key
        replay,tick,anchor=encounter_examples[key]
        situations.append(dict(ID=cid,角色=roster[cid],操作=style,角色侧=role,起点=origin,场景=group,
                               模式=pattern,选择=option,压起身标注=meaty,无敌标注=invincible,侧事件=n,
                               示例对局=replay,来源接触位置=tick,片段锚点=anchor))
    options,coverage=option_report(roster,players,option_outcomes,option_games,option_examples,option_classes)
    option_events=sum(row['样本'] for row in options)
    require(option_events==sum(encounters.values())==sum(row['样本'] for row in coverage
            if row['角色侧']=='全部'),'ranked option counts differ')
    return dict(action_matches=len({i for i,_ in indexes}),action_events=len(indexes),
                adjacent_pairs=sum(v for key,v in pairs.items() if key[0]==0),
                resolved_scenarios=resolved_encounters,situations=situations,digest=audit['clip_sha256'],matches=len(replays),resolved_sides=len(players),
                clips=sum(count.values()),counts=dict(count),scenarios=report,labels=labels,transitions=transitions,
                options=options,option_coverage=coverage,option_groups=len(options),option_side_events=option_events,
                option_coverage_rows=len(coverage),option_scope='Source roleOption.option and roleOption.move only; '
                'outcome labels counted as supplied, no outcome-to-input inference or success rate. '
                'Corner/burnout require agreement of explicit P1/P2 scenario context and anchor interval; '
                'throw range is explicit source inThrowRange only. Unknown is missing or conflicting evidence. '
                'Coverage includes one overall row per purchased character/style and details by role/origin/class; '
                'do not add overall and detail counts. Assigned side/game counts are the per character/style denominator.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('ranked',type=Path)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    roster={c['id']:c['name'] for c in json.loads(DEFAULT.read_bytes())['characters']}
    report=priorities(args.ranked,roster)
    args.out.mkdir(parents=True,exist_ok=True)
    for k in ('scenarios','labels','transitions','situations','options','option_coverage'):
        rows=report.pop(k)
        name='options-coverage' if k=='option_coverage' else k
        with (args.out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f)
            if rows:
                w.writerow(rows[0])
            elif k=='options':
                w.writerow(OPTION_COLUMNS)
            for row in rows:
                w.writerow(map(_safe_cell,row.values()))
    (args.out/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report)


if __name__=='__main__':
    main()
