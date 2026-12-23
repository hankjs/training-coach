"""Index source statements worth testing. These are search tags, never live rules."""
import csv
import io
import re
from collections import defaultdict

PATTERNS={
    '距离或时机':r'\b(?:spacing|spaced|distance|point.blank|close range|maximum range|max range|tip range|late active|hits late|meaty|farther|further away)\b',
    '站蹲差异':r'\b(?:crouching|standing opponents?|crouchers?)\b',
    '空地或高度':r'\b(?:airborne opponents?|grounded opponents?|height|how high|air hit|airborne hit|juggle)\b',
    '分段':r'\b(?:(?:second|third|[1234](?:st|nd|rd|th)) hit\b|[2-9][ -]hits?\b|multi[ -]?hit)',
    '墙角':r'\b(?:corner|wall splat)\b',
    '命中状态':r'\b(?:punish counter|counter[ -]hit)\b',
    '飞行道具':r'\bprojectiles?\b',
}


def rows(effects):
    actions=defaultdict(set)
    for action,links in effects['reference'].items():
        for link in links:
            actions[link['key']].add(action)
    for name,sources in sorted(effects['source_moves'].items()):
        for source in sources:
            notes=source.get('extraInfo') or []
            if isinstance(notes,str):
                notes=[notes]
            tags=[]
            selected=[]
            for tag,pattern in PATTERNS.items():
                matches=[s for s in notes if isinstance(s,str) and re.search(pattern,s,re.I)]
                if matches:
                    tags.append(tag)
                    selected.extend(matches)
            if '~' in str(source.get('range','')):
                tags.append('射程区间')
            if re.search(r'\d\(\d+\)\d',str(source.get('active',''))):
                tags.append('有效帧间隔')
            damage=str(source.get('dmg',''))
            if re.search(r'\d\s*(?:[x×*])\s*\d',damage,re.I) and '分段' not in tags:
                tags.append('分段')
            if '~' in damage:
                tags.append('伤害区间')
            if source.get('hcWinNotes'):
                tags.append('取消说明')
            yield [name,' / '.join(sorted(actions[name])),source.get('numCmd'),source.get('ezCmd'),
                   '、'.join(tags),source.get('range'),source.get('active'),source.get('dmg'),
                   source.get('onHit'),source.get('onBlock'),source.get('hcWinNotes'),
                   ' | '.join(dict.fromkeys(selected)),effects['fat']['revision'],source.get('onPC'),
                   source.get('hitstop'),source.get('hitstun'),source.get('blockstun'),
                   source.get('fullActive'),source.get('fullDmg'),source.get('hcWinSpCa'),source.get('hcWinTc')]


COLUMNS=['关联动作','经典输入','现代输入','待核对条件（关键词）','资料射程','有效帧',
         '伤害','命中有利','格挡有利','取消说明','来源备注摘录','FAT 版本','惩罚康命中',
         '命中停顿','受击硬直','防御硬直','完整有效帧','完整伤害','必杀或超必取消','目标连段取消']


def table(effects):
    buf=io.StringIO()
    writer=csv.writer(buf)
    writer.writerow(['英格丽德招式',*COLUMNS])
    writer.writerows(rows(effects))
    return buf.getvalue().encode('utf-8-sig')


def roster_table(knowledge, roster):
    """Preserve ambiguous and missing links. Names are scoped to each fighter."""
    sources=defaultdict(lambda:defaultdict(list))
    for move in knowledge['moves']:
        sources[move['character']][move['key']].append(move['raw'])
    buf=io.StringIO()
    writer=csv.writer(buf)
    writer.writerow(['游戏版本','角色编号','角色','招式',*COLUMNS])
    for cid,meta in roster['characters'].items():
        if cid=='common':
            continue
        char=knowledge['curriculum']['characters'][meta['name']]
        moves={m['id']:m for m in char['moves']}
        links={action:[moves[mid] for mid in link.get('moves',[])] for action,link in char['action_links'].items()}
        for row in rows(dict(reference=links,source_moves=sources[char['name']],fat=knowledge['sources']['fat'])):
            writer.writerow([roster['build'],cid,char['name'],*row])
    return buf.getvalue().encode('utf-8-sig')
