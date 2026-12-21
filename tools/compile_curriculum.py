"""Compile all-character reference indexes, without granting runtime authority.

Exact notation links are candidates, not a proof that an action, variant, control
route or installed patch matches. Conditional frame expressions remain strings.
"""
import hashlib
import math
import re
import unicodedata
from collections import Counter

SCHEMA = 'footwork-coach.curriculum.v1'


def identity(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', str(value)).casefold() if c.isalnum())


def notation(value):
    if not isinstance(value, str):
        return None
    value = re.sub(r'[\s+]', '', value.upper())
    # Do not collapse follow-ups, held variants, alternate inputs or charge
    # directions. In particular, [4]6 is not the same input as 46.
    if re.fullmatch(r'[LMH][PK]', value):
        return '5' + value
    if re.fullmatch(r'(?:[1-9]+|\[[1-9]\][1-9]+)(?:[LMH][PK]|PP|KK)', value):
        return value
    return None


def exact(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return value
    return None


def compile_curriculum(frames, commands, sources):
    characters, by_id, link_count, ambiguous = {}, {}, 0, 0
    catalog_by_name = {}
    for cid, entry in commands['characters'].items():
        key = identity(entry['name'])
        if key in catalog_by_name:
            raise ValueError('Ambiguous command character identity: ' + key)
        catalog_by_name[key] = (cid, entry)
    for label, entry in sorted(frames.items()):
        key = identity(label)
        if not key or key in characters:
            raise ValueError('Ambiguous frame character identity: ' + label)
        rows, index = [], {}
        for group, moves in sorted(entry['moves'].items()):
            for move_key, move in moves.items():
                cmd = notation(move.get('numCmd'))
                rid = hashlib.sha256((key + '\0' + group + '\0' + move_key).encode()).hexdigest()[:24]
                row = {'id': 'fat:' + rid, 'key': move_key, 'group': group,
                       'name': move.get('moveName', move_key), 'notation': move.get('numCmd'),
                       'notation_key': cmd, 'modern': move.get('ezCmd'), 'move_type': move.get('moveType'),
                       'startup': exact(move.get('startup')), 'on_block': exact(move.get('onBlock')),
                       'active': exact(move.get('active')), 'recovery': exact(move.get('recovery')),
                       'raw_active': move.get('active'),
                       'raw_startup': move.get('startup'), 'raw_on_block': move.get('onBlock'),
                       'raw_recovery': move.get('recovery'), 'raw_range': move.get('range'),
                       'cancel_tags': move.get('xx'), 'notes': move.get('extraInfo', []),
                       'ground_normal': move.get('moveType') == 'normal' and cmd is not None
                                        and re.fullmatch(r'[123456][LMH][PK]', cmd) is not None,
                       'modern_routes': [], 'modern_status': 'listed' if move.get('ezCmd') else 'unknown',
                       'runtime_verified': False, 'executable': False}
                rows.append(row)
                if cmd:
                    index.setdefault(cmd, []).append(row['id'])
        source = catalog_by_name.get(key)
        links = {}
        rows_by_id = {r['id']: r for r in rows}
        availability = {}
        if source:
            cid, catalog = source
            by_id[cid] = key
            for aid, action in catalog['actions'].items():
                cmd = notation(action.get('classic'))
                matches = index.get(cmd, [])
                if matches:
                    links[aid] = {'moves': matches, 'basis': 'exact_classic_notation',
                                  'runtime_verified': False}
                    link_count += 1
                    ambiguous += len(matches) > 1
                    for rid in matches:
                        row = rows_by_id[rid]
                        availability.setdefault(rid, set()).add(action.get('support'))
                        for route in (action.get('modern'), action.get('motion')):
                            if route and action.get('support') != 'classic_only' and route not in row['modern_routes']:
                                row['modern_routes'].append(route)
        for row in rows:
            support = availability.get(row['id'], set())
            if row['modern'] and support == {'classic_only'}:
                row['modern_status'] = 'conflict'
            elif row['modern_routes'] or row['modern']:
                row['modern_status'] = 'listed'
            elif support == {'classic_only'}:
                row['modern_status'] = 'unlisted'
        characters[key] = {'name': label, 'character_id': source[0] if source else None,
                           'stats': entry.get('stats', {}), 'moves': rows, 'action_links': links,
                           'states': sorted(entry['moves']),
                           'coverage': {'moves': len(rows), 'command_actions': len(source[1]['actions']) if source else 0,
                                        'linked_actions': len(links), 'runtime_verified': False}}
    return {'schema': SCHEMA, 'characters': characters, 'by_id': by_id,
            'order': sorted(characters), 'sources': sources,
            'coverage': {'characters': len(characters), 'linked_actions': link_count,
                         'ambiguous_action_links': ambiguous,
                         'missing_command_characters': [c['name'] for c in characters.values() if c['character_id'] is None],
                         'verified_counter_pairs': 0},
            'runtime_verified': False, 'executable': False}


def coverage_markdown(data):
    counts = Counter()
    lines = ['# 全角色参考覆盖', '',
             '由 `tools/compile_curriculum.py` 从固定来源生成。动作与帧表仅按完整、精确的经典指令连接，',
             '保留全部状态与歧义；不证明本机映射或应对成立。缺少现代指令表示未知。', '',
             '| 角色 | 帧表记录 | 指令动作 | 指令可连接动作 | 状态 |', '| --- | ---: | ---: | ---: | --- |']
    for key in data['order']:
        c = data['characters'][key]
        v = c['coverage']
        lines.append(f"| {c['name']} | {v['moves']} | {v['command_actions']} | {v['linked_actions']} | {', '.join(c['states'])} |")
        counts.update(moves=v['moves'], commands=v['command_actions'], links=v['linked_actions'])
    lines += ['', f"总计 {len(data['order'])} 个角色、{counts['moves']} 条帧表记录、{counts['commands']} 个指令动作。",
              f"精确指令连接 {counts['links']} 个动作，其中 {data['coverage']['ambiguous_action_links']} 个存在多状态/多变体歧义。",
              '没有指令目录：' + '、'.join(data['coverage']['missing_command_characters']),
              '实机验证的应对配对：0。所有候选只用于阅读和选择练习；不会生成攻击输入。', '']
    return '\n'.join(lines)
