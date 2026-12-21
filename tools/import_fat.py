#!/usr/bin/env python3
"""Build an offline reference and an auditable coverage report. Never infer action IDs."""
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / 'data/vendor/FAT'
RUNTIME = ROOT / 'reframework/data/FootworkCoach'
FIELDS = ('startup', 'active', 'recovery', 'total', 'onBlock', 'range', 'ezCmd', 'xx')


def exact_number(value):
    # Preserve conditional strings such as "19(20)"; coercion would invent a rule.
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def build():
    source = (VENDOR / 'SF6FrameData.json').read_bytes()
    data = json.loads(source)
    provenance = json.loads((VENDOR / 'provenance.json').read_text())
    records, by_character, coverage = [], [], Counter()
    for character, entry in data.items():
        count = 0
        for group, moves in entry.get('moves', {}).items():
            for key, move in moves.items():
                if not isinstance(move, dict):
                    continue
                count += 1
                row = {'character': character, 'group': group, 'key': key,
                       'name': move.get('moveName', key), 'raw': move,
                       'numeric': {f: exact_number(move.get(f)) for f in FIELDS if f not in ('ezCmd', 'xx')},
                       'status': 'reference_only', 'runtime_action_id': None,
                       'game_build_verified': False, 'counter_options_verified': False}
                records.append(row)
                for f in FIELDS:
                    v = move.get(f)
                    if v is not None and v != '' and v != []:
                        coverage[f] += 1
                if any(isinstance(move.get(f), str) for f in ('startup', 'active', 'recovery', 'total', 'onBlock')):
                    coverage['conditional_or_text_frame_rows'] += 1
        by_character.append({'character': character, 'rows': count})
    audit = {'schema': 1, 'source': provenance, 'source_sha256': hashlib.sha256(source).hexdigest(),
             'characters': len(by_character), 'move_rows': len(records), 'fields_present': dict(coverage),
             'by_character': by_character, 'runtime_mapped_rows': 0, 'validated_counter_pairs': 0,
             'installed_game_build_verified': False,
             'notes': ['Row count includes variants and non-attack entries; it is not a count of distinct attacks.',
                       'A missing Modern command is unknown, not proof of unavailability.',
                       'Range units and geometry have not been calibrated to this adapter.',
                       'Reference coverage is not proof that every current playable character is covered.']}
    RUNTIME.mkdir(parents=True, exist_ok=True)
    (RUNTIME / 'move_reference.json').write_text(json.dumps({'schema': 1, 'source': provenance, 'moves': records}, ensure_ascii=False, separators=(',', ':')) + '\n')
    (ROOT / 'data/coverage.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2) + '\n')
    counts = '\n'.join(f"| {c['character']} | {c['rows']} |" for c in by_character)
    (ROOT / 'docs/数据覆盖.md').write_text(f'''# 离线招式数据覆盖

快照来源：[FAT](https://github.com/D4RKONION/FAT)，提交 `{provenance['commit']}`。
整理日期 {provenance['fetched_on']}；没有核对 Steam Deck 上的游戏版本。运行时不联网。

快照包含 **{len(by_character)} 个角色名称、{len(records)} 条招式/状态/变体记录**。
这些数字描述快照，并不证明覆盖了当前游戏的全部可用角色。

| 字段 | 有值的记录 |
| --- | ---: |
| 发生 startup | {coverage['startup']} |
| 持续 active | {coverage['active']} |
| 收招 recovery | {coverage['recovery']} |
| 总时长 total | {coverage['total']} |
| 被防帧差 onBlock | {coverage['onBlock']} |
| 距离 range | {coverage['range']} |
| Modern 指令 ezCmd | {coverage['ezCmd']} |
| 取消标签 xx | {coverage['xx']} |

有 {coverage['conditional_or_text_frame_rows']} 条记录的帧数字段包含文本条件；原样保存，不能直接当单一数值。
缺少 Modern 指令不等于不能使用。`range` 尚未和运行时中心距离对应，不能直接当作有效打击距离。

目前 **游戏动作 ID 映射为 0，实机验证的应对组合为 0**。所有公共记录都是“参考数据”。
程序不会把公共表中的招式名自动认成某个 Action ID，也不会把“负几帧”直接变成“保证确反”。
运行时规则使用单独登记的动作、控制方式、版本、距离和不可取消条件。

应对还取决于：双方能否行动、站蹲/空中姿态、距离与位移、取消与派生、无敌/护甲、资源、
现代/经典输入、角落、角色特殊状态。现有快照不足以证明这些组合全部成立。

推荐分三层：观察事实；条件候选；经过同版本场景复测的选项。当前没有预装第三层配对。
手动登记动作只表示你确认了映射，不会把整个对局方案升级成已验证。

| 角色名称 | 记录数 |
| --- | ---: |
{counts}

机器可读统计：`data/coverage.json`。生成命令：`python3 tools/import_fat.py`。
完整原始数据与 GPL 许可证一并保留在 `data/vendor/FAT/`。
''')
    return audit


if __name__ == '__main__':
    audit = build()
    print(json.dumps({k: audit[k] for k in ('characters', 'move_rows', 'fields_present', 'runtime_mapped_rows', 'validated_counter_pairs')}, ensure_ascii=False, indent=2))
