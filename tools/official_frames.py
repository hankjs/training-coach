"""Import saved CAPCOM Frame Data pages without fetching data or running scripts.

    python3 tools/official_frames.py official --out derived [--require-complete]

Input is a directory of classic/<slug>.html and modern/<slug>.mhtml (either
format is supported under either style), or a single browser save. A row's
source_sha256 identifies the original file in pages. raw retains footnotes,
symbolic results and the filenames of controller icons. Alternate commands
and damage annotations are independent. Skip absent or command_uncertain
inputs when generating candidates, and check the conditions and notes.
active_segments contains bounded inclusive frame pairs. A final open range
is reported separately in active_until_landing_from. For starred variants,
conditional_values lists the base and footnoted values in display order.
No page is evidence of a Steam build, verified input, or measured contact.
"""
import argparse
import csv
from email import policy
from email.parser import BytesParser
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote, urlsplit


STYLES = ('classic', 'modern')
SUFFIXES = ('.html', '.htm', '.mhtml', '.mht')
ALIASES = {'akuma': 'gouki_akuma', 'mbison': 'vega_mbison'}
ROSTER = {ALIASES.get(c['name'].lower(), c['name'].lower()): c['id']
          for c in json.loads(Path(__file__).with_name('training_roster.json').read_text(encoding='utf-8'))['characters']}
FIELDS = {
    'startup_frame': 'startup', 'active_frame': 'active', 'recovery_frame': 'recovery',
    'hit_frame': 'hit_advantage', 'block_frame': 'block_advantage', 'cancel': 'cancel',
    'damage': 'damage', 'combo_correct': 'combo_scaling', 'drive_gauge_gain_hit': 'drive_gain_hit',
    'drive_gauge_lose_dguard': 'drive_loss_block', 'drive_gauge_lose_punish': 'drive_loss_punish',
    'sa_gauge_gain': 'super_gain', 'attribute': 'attribute', 'note': 'notes',
}
DIRECTIONS = {'dl': '1', 'd': '2', 'dr': '3', 'l': '4', 'nutral': '5', 'neutral': '5',
              'r': '6', 'ul': '7', 'u': '8', 'ur': '9'}
BUTTONS = {f'icon_{button}{suffix}': strength + letter
           for button, letter in (('punch', 'P'), ('kick', 'K'))
           for suffix, strength in (('', ''), ('_l', 'L'), ('_m', 'M'), ('_h', 'H'))}
BUTTONS.update({'modern_auto': 'AUTO', 'modern_sp': 'SP', 'modern_l': 'L', 'modern_m': 'M',
                'modern_h': 'H', 'modern_dl': 'DI', 'modern_dp': 'DP', 'icon_throw': 'THROW',
                'key-all': 'ATK'})
OPERATORS = {'key-plus': '+', 'key-or': '/', 'arrow_3': '>', 'key-barrage': '[连打]'}


def _clean(text):
    return ' '.join(text.split())


def _file(src):
    return Path(unquote(urlsplit(src).path)).name if src and not src.startswith('data:') else ''


class _Element:
    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = {key: value or '' for key, value in attrs}
        self.children = []

    def has(self, name):
        return any(c == 'frame_' + name or c.startswith('frame_' + name + '__')
                   for c in self.attrs.get('class', '').split())

    def find(self, tag):
        for child in self.children:
            if isinstance(child, _Element):
                if child.tag in ('template', 'script', 'style') or (child.tag == 'noscript' and tag != 'img'):
                    continue
                if child.tag == tag:
                    yield child
                yield from child.find(tag)

    def parts(self, skip=None):
        for child in self.children:
            if child is skip:
                continue
            if isinstance(child, str):
                yield child
            elif child.tag == 'img':
                yield child
            elif child.tag not in ('script', 'style', 'noscript', 'template'):
                yield from child.parts()
                if child.tag in ('br', 'p', 'li', 'div', 'label'):
                    yield '\n'

    def text(self):
        text = ''.join(p if isinstance(p, str) else '[' + _file(p.attrs.get('src', '')) + ']'
                       for p in self.parts())
        return '\n'.join(_clean(line) for line in text.splitlines() if _clean(line))


class _Document(HTMLParser):
    """Read the page as markup only. Ignore embedded JSON, scripts and styles."""
    VOID = set('area base br col embed hr img input link meta param source track wbr'.split())

    def __init__(self, html):
        super().__init__()
        self.root = _Element('document', ())
        self.stack = [self.root]
        self.feed(html)
        self.close()
        if any(e.tag == 'table' for e in self.stack):
            raise ValueError('截断的表格')

    def handle_starttag(self, tag, attrs):
        item = _Element(tag, attrs)
        self.stack[-1].children.append(item)
        if tag not in self.VOID:
            self.stack.append(item)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                if any(e.tag in ('table', 'tbody', 'tr', 'td') for e in self.stack[i+1:]):
                    raise ValueError('不完整的表格结构')
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.stack[-1].tag not in ('script', 'style', 'template'):
            self.stack[-1].children.append(re.sub(r'\s+', ' ', data))


def _read(data):
    if data.removeprefix(b'\xef\xbb\xbf').lstrip().startswith(b'<'):
        return data.decode('utf-8-sig'), [], None
    message = BytesParser(policy=policy.default).parsebytes(data)
    if message.get_content_type() != 'multipart/related':
        raise ValueError('需要 HTML 或 MHTML 网页存档')
    part = next((part for part in message.walk() if part.get_content_type() == 'text/html'), None)
    if part is None or message.defects or part.defects:
        raise ValueError('网页存档不完整')
    urls = [url for url in (message.get('Snapshot-Content-Location'), part.get('Content-Location')) if url]
    return part.get_payload(decode=True).decode(part.get_content_charset() or 'utf-8'), urls, message.get('Date')


def _slug(url):
    parsed = urlsplit(url)
    match = re.fullmatch(r'/6/[a-zA-Z-]+/character/([a-z0-9_-]+)/frame/?', parsed.path)
    if parsed.scheme != 'https' or parsed.netloc != 'www.streetfighter.com' or not match:
        raise ValueError(f'非官方帧表网址 {url}')
    return match[1]


def _identity(root, urls):
    primary = [e.attrs.get('content', '') for e in root.find('meta') if e.attrs.get('property') == 'og:url']
    canonical = [e.attrs.get('href', '') for e in root.find('link') if e.attrs.get('rel') == 'canonical']
    sources = urls + primary + canonical
    if not sources or len({_slug(url) for url in sources}) != 1:
        raise ValueError('缺少官方来源或角色网址不一致')
    slug = _slug(sources[0])
    title = unicodedata.normalize('NFKC', next((e.text() for e in root.find('title')), ''))
    name = re.split(r'\s+FRAME DATA\b', title, flags=re.I)[0]
    if not name or name == title:
        raise ValueError('缺少官方帧表标题')
    normalized = re.sub('[^a-z0-9]', '', name.lower())
    # Rendered zh-hans names can mix scripts. The official URL remains
    # authoritative; only purely Latin titles can be compared to its slug.
    if name.isascii() and normalized not in (*slug.split('_'), slug.replace('_', '')):
        raise ValueError(f'帧表标题与角色不符 {name} / {slug}')
    return slug, name, sources[0]


def _active_style(root):
    active = set()
    for li in root.find('li'):
        if li.has('movelist_active'):
            for img in li.find('img'):
                for style in STYLES:
                    if _file(img.attrs.get('src', '')) == f'logo-{style}.png':
                        active.add(style)
    if len(active) > 1:
        raise ValueError('激活了多个操作标签')
    return next(iter(active), None)


def _token(part):
    if isinstance(part, str):
        return dict(kind='text', value=_clean(part))
    file = _file(part.attrs.get('src', ''))
    stem = Path(file).stem.lower()
    if stem.startswith('key-') and stem[4:] in DIRECTIONS:
        kind, value = 'direction', DIRECTIONS[stem[4:]]
    elif stem in ('key-lc', 'key-dc', 'key-rc'):
        kind, value = 'charge', '[' + DIRECTIONS[stem[4]] + ']'
    elif stem == 'key-circle':
        kind, value = 'motion', '360'
    elif stem in BUTTONS:
        kind, value = 'button', BUTTONS[stem]
    elif stem in OPERATORS:
        kind, value = 'operator', OPERATORS[stem]
    else:
        kind, value = 'unknown', '[' + (file or part.attrs.get('alt') or '?') + ']'
    return dict(kind=kind, value=value, file=file, alt=part.attrs.get('alt', ''))


def _command(parts):
    tokens = []
    chunks = []
    conditions = []
    for part in parts:
        token = _token(part)
        kind, value = token['kind'], token['value']
        if not value:
            continue
        prev = tokens[-1] if tokens else {}
        if (kind == 'text' and prev.get('kind') == 'button' and re.match(r'^[LMH]\b', value)
                and prev['value'][0] == value[0]):
            prev['label'] = value[0]
            value = token['value'] = value[1:].strip()
            if not value:
                continue
        if kind == 'text' and any(c.isalpha() for c in value):
            conditions.append(value)
        if kind == 'button' and prev.get('kind') == 'button':
            chunks.append('+')
        if kind == 'motion' and prev.get('kind') == 'motion':
            chunks.append(' ')
        chunks.append(f' {value} ' if kind == 'text' or value in ('>', '/') else value)
        tokens.append(token)
    has_input = any(t['kind'] in ('direction', 'button', 'charge', 'motion') for t in tokens)
    return dict(tokens=tokens, command=_clean(''.join(chunks)), conditions=conditions, has_input=has_input)


def _inputs(element, style):
    # Modern shortcuts may have a separate motion inside a parenthesized
    # span. These two inputs are alternatives, not one sequence.
    options = [c for c in element.children if isinstance(c, _Element) and c.tag == 'span'
               and style == 'modern' and any(c.find('img'))]
    alternate = None
    other = None
    if options:
        other = options[0]
        parts = list(other.parts())
        if (len(options) != 1 or not parts or not isinstance(parts[0], str) or not isinstance(parts[-1], str)
                or not parts[0].lstrip().startswith('(') or not parts[-1].rstrip().endswith(')')):
            # Some moves list two shortcuts and two parenthesized motions
            # in one cell. Never flatten that cell into a single recipe.
            inputs = _command(element.parts())
            inputs.update(command=element.text(), alternate=None, command_uncertain=True)
            return inputs
        parts[0] = parts[0].lstrip()[1:]
        parts[-1] = parts[-1].rstrip()[:-1]
        alternate = _command(parts)
    inputs = _command(element.parts(skip=other))
    unparsed = any(t['kind'] == 'unknown' for group in (inputs, alternate) if group for t in group['tokens'])
    return dict(**inputs, alternate=alternate, command_uncertain=unparsed)


def _number(value):
    match = re.fullmatch(r'[*※]?([+-]?\d+)', value)
    if match:
        return int(match[1])


def _segments(text):
    """Use the expanded ranges instead of counting inactive gaps as hits."""
    if not text:
        return [], []
    result, marked = [], []
    for part in re.split(r'[,，、\n]|(?<=\d)\s+(?=\d+\s*[-–])', text):
        match = re.fullmatch(r'\s*(?:\[\*\d+\]\s*)?(\d+)(?:\s*[-–]\s*(\d+))?\s*\*?\s*', part)
        if not match:
            return None, []
        start, end = int(match[1]), int(match[2] or match[1])
        if start > end:
            return None, []
        result.append([start, end])
        if '*' in part:
            marked.append(len(result))  # one-based indices into active_segments
    return result, marked


def _move(cells):
    if len(cells) != len(FIELDS) + 1 or not cells[0].has('skill'):
        raise ValueError('帧表列数或招式列不符')
    names = [e.text() for e in cells[0].find('span') if e.has('arts')]
    commands = [(style, e) for e in cells[0].find('p') for style in STYLES if e.has(style)]
    if len(names) != 1 or not names[0] or len(commands) != 1:
        raise ValueError(f'无法确认招式或操作类型 {names}')
    style, command = commands[0]
    raw = {'command': command.text()}
    for (css, field), cell in zip(FIELDS.items(), cells[1:]):
        if not cell.has(css):
            raise ValueError(f'帧表缺少字段 {field}')
        raw[field] = cell.text()
    label = next(cells[2].find('label'), None)
    detail = next((d for d in cells[2].find('div') if d.has('ex')), None)
    if label is not None:
        raw['active'] = label.text()
    raw['active_detail'] = detail.text() if detail else ''
    active = raw['active_detail'] or raw['active']
    until = re.fullmatch(r'(?:(.*)[,，]\s*)?(\d+)-until landing', active, re.I)
    segments, marked_segments = _segments(until[1] if until else active)
    startup = raw['startup']
    parts = [int(n) for n in startup.split('+')] if re.fullmatch(r'\d+(?:\+\d+)+', startup) else None
    total = re.fullmatch(r'[*※]?(\d+) total frames?', raw['recovery'], re.I)
    landing = re.fullmatch(r'[*※]?(?:(\d+)\+)?(\d+) (?:frame\(s\) after|frames? of recovery upon) landing',
                           raw['recovery'], re.I)
    values = {k: _number(raw[k]) for k in ('startup', 'recovery', 'hit_advantage', 'block_advantage',
                                           'drive_gain_hit', 'drive_loss_block', 'drive_loss_punish', 'super_gain')}
    inputs = _inputs(command, style)
    inputs['conditions'][:0] = re.findall(r'\[[^\]]+\]', names[0])
    variants = {}
    raw_values = {k: raw[k] for k in ('startup', 'recovery', 'hit_advantage', 'block_advantage', 'damage')}
    # A damage annotation can occur without a second command, and vice
    # versa. Never impute a missing value from a motion or another style.
    pair = re.fullmatch(r'([^()]*)\(([^()]*)\)', raw['damage'])
    if pair and style == 'modern':
        raw_values.update(damage=pair[1].strip(), alternate_damage=pair[2].strip())
    for key, value in raw_values.items():
        marked = re.fullmatch(r'([+-]?\d+)\*([+-]?\d+)', value)
        if marked:
            variants[key] = [int(marked[1]), int(marked[2])]
    return dict(name=names[0], style=style, raw=raw, **inputs, **values,
                startup_parts=parts, active_segments=segments, active_footnotes=marked_segments,
                total_frames=int(total[1]) if total else None,
                active_until_landing_from=int(until[2]) if until else None,
                landing_recovery=int(landing[2]) if landing else None,
                pre_landing_recovery=int(landing[1]) if landing and landing[1] else None,
                damage=_number(raw_values['damage']), alternate_damage=_number(raw_values.get('alternate_damage', '')),
                conditional_values=variants, cancel=raw['cancel'],
                attribute=raw['attribute'], combo_scaling=raw['combo_scaling'], notes=raw['notes'])


def parse_page(path, *, expected_style=None, expected_slug=None):
    """Return one page with source provenance and move rows in display order."""
    path = Path(path)
    data = path.read_bytes()
    html, urls, date = _read(data)
    root = _Document(html).root
    slug, name, source_url = _identity(root, urls)
    if expected_slug and slug != ALIASES.get(expected_slug, expected_slug):
        raise ValueError(f'角色不一致 {expected_slug} / {slug}')
    sha = hashlib.sha256(data).hexdigest()
    style = _active_style(root)
    bodies = [t for t in root.find('tbody') if any(e.has('skill') for e in t.find('td'))]
    if len(bodies) != 1:
        raise ValueError('缺少唯一的公开帧表')
    rows = []
    category = None
    for tr in bodies[0].find('tr'):
        cells = list(tr.find('td'))
        if tr.has('heading') and len(cells) == 1:
            category = cells[0].text()
            continue
        if not category:
            raise ValueError('缺少招式分类')
        row = _move(cells)
        style = style or row['style']
        if row['style'] != style or expected_style and expected_style != style:
            raise ValueError(f'操作类型不一致 {expected_style or style} / {row["style"]}')
        row.update(slug=slug, character_id=ROSTER.get(slug), category=category,
                   row=len(rows)+1, source_sha256=sha)
        rows.append(row)
    if not rows:
        raise ValueError('帧表为空')
    vitality = next((e.text() for p in root.find('p') if p.has('attention') for e in p.find('span')), '')
    return dict(slug=slug, character_id=ROSTER.get(slug), character=name, style=style,
                vitality=_number(vitality), source_url=source_url, source_sha256=sha,
                source_file=path.name, saved_at=str(date) if date else None, game_build=None,
                row_count=len(rows), rows=rows)


def _capture_info(path):
    """The fetcher commits a capture only after both tabs have been saved."""
    slug = path.stem
    root = path.parent.parent
    sidecar = root/(slug + '.json')
    if not sidecar.is_file():
        return None
    info = json.loads(sidecar.read_text(encoding='utf-8'))
    if not isinstance(info, dict) or info.get('url') != f'https://www.streetfighter.com/6/zh-hans/character/{slug}/frame':
        raise ValueError(f'采集记录网址不符 {sidecar}')
    for style in STYLES:
        saved = root/style/(slug + '.html')
        if not saved.is_file() or hashlib.sha256(saved.read_bytes()).hexdigest() != info.get(style):
            raise ValueError(f'采集记录与原件摘要不符 {saved}')
    return info


def collect(root):
    """Report absent styles explicitly. Never fill their rows from another page."""
    root = Path(root)
    files = ([root] if root.is_file() else
             [p for style in STYLES for p in sorted((root/style).glob('*'))
              if p.is_file() and not p.name.startswith('.') and p.suffix.lower() in SUFFIXES])
    if not files:
        raise ValueError('未找到 classic 或 modern 子目录中的帧表原件')
    pages, rows, seen, captures, pending = [], [], set(), {}, []
    for path in files:
        style = path.parent.name if path.parent.name in STYLES else None
        info = None
        if style:
            if path.stem not in captures:
                captures[path.stem] = _capture_info(path)
            info = captures[path.stem]
            if info is None and (path.parent.parent/'.next').exists():
                pending.append(f'{style}/{path.name}')
                continue
        try:
            page = parse_page(path, expected_style=style, expected_slug=path.stem if style else None)
        except (ValueError, LookupError) as exc:
            raise ValueError(f'{path}  {exc}') from exc
        if info:
            if page['source_sha256'] != info[style] or page['source_url'] != info['url']:
                raise ValueError(f'导入时已保存页面与采集记录不符 {path}')
            page['capture_started_ms'] = info.get('started')
        key = page['style'], page['slug']
        if key in seen:
            raise ValueError(f'同一角色与操作方式有重复来源 {path}')
        seen.add(key)
        rows.extend(page.pop('rows'))
        pages.append(page)
    if not pages:
        raise ValueError('没有完成经典和现代双份校验的采集记录')
    missing = [dict(slug=slug, character_id=ROSTER.get(slug), style=style)
               for slug in sorted(set(ROSTER) | {p['slug'] for p in pages}) for style in STYLES
               if (style, slug) not in seen]
    unknown = sorted({t['file'] for r in rows for inputs in (r, r['alternate']) if inputs
                      for t in inputs['tokens'] if t['kind'] == 'unknown'})
    return dict(schema='footwork.official-frames.v1', game_build=None, version_status='unverified',
                pages=pages, rows=rows, missing=missing, pending=pending, unknown_icons=unknown,
                uncertain_command_count=sum(r['command_uncertain'] for r in rows),
                unparsed_active_count=sum(r['active_segments'] is None and r['active_until_landing_from'] is None
                                          for r in rows))


CATEGORIES = {'Normal Moves': '普通技', 'Unique Attacks': '特殊技', 'Special Moves': '必杀技',
              'Super Arts': '超级必杀技', 'Throws': '投技', 'Common Moves': '共通动作'}
HEADERS = ('角色', '角色编号', '操作方式', '分类', '表内序号', '招式名', '输入指令', '括号输入', '指令附带条件', '输入解析',
           '发生帧', '有效帧原文', '有效帧分段原文', '收招原文', '总帧数', '落地后恢复帧',
           '命中帧差', '防御帧差', '取消', '伤害原文', '伤害', '括号伤害', '连段补正', '命中斗气增加', '防御斗气减少',
           '惩罚反击斗气减少', '必杀技量表增加', '攻击属性', '备注', '图标与原文',
           '体力值', '游戏版本', '原件文件名', '原件SHA256', '官方页面')


def _safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')) and _number(value) is None:
        return "'" + value
    return value


def export(data, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out/'official-frames.json').write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    pages = {p['source_sha256']: p for p in data['pages']}
    with (out/'official-frames.csv').open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADERS)
        for row in data['rows']:
            raw = row['raw']
            page = pages[row['source_sha256']]
            status = '待核对' if row['command_uncertain'] else '已提取' if row['has_input'] else '未列输入图标'
            cells = (page['character'], row['character_id'], '经典' if row['style'] == 'classic' else '现代',
                     CATEGORIES.get(row['category'], row['category']), row['row'], row['name'], row['command'],
                     row['alternate']['command'] if row['alternate'] else '', ' / '.join(row['conditions']), status,
                     raw['startup'], raw['active'], raw['active_detail'],
                     raw['recovery'], row['total_frames'], row['landing_recovery'], raw['hit_advantage'],
                     raw['block_advantage'], raw['cancel'], raw['damage'], row['damage'], row['alternate_damage'],
                     raw['combo_scaling'], raw['drive_gain_hit'],
                     raw['drive_loss_block'], raw['drive_loss_punish'], raw['super_gain'], raw['attribute'],
                     raw['notes'], raw['command'], page['vitality'], '未核对', page['source_file'],
                     page['source_sha256'], page['source_url'])
            writer.writerow(map(_safe_cell, cells))


def main(argv=None):
    parser = argparse.ArgumentParser(description='从本地街霸 6 官方帧表网页存档导出 CSV 和 JSON')
    parser.add_argument('root', type=Path, help='单份网页存档或含 classic、modern 子目录的原件目录')
    parser.add_argument('--out', type=Path, required=True, help='输出目录')
    parser.add_argument('--require-complete', action='store_true', help='要求名单中的角色均有经典和现代帧表')
    args = parser.parse_args(argv)
    try:
        data = collect(args.root)
        required = [m for m in data['missing'] if m['character_id'] is not None]
        if args.require_complete and required:
            missing = ', '.join(m['style'] + '/' + m['slug'] for m in required)
            raise ValueError('缺少帧表 ' + missing)
        export(data, args.out)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(pages=len(data['pages']), rows=len(data['rows']), missing=len(data['missing']),
                          pending=data['pending'], uncertain_command_count=data['uncertain_command_count'],
                          unknown_icons=data['unknown_icons'], unparsed_active_count=data['unparsed_active_count']),
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
