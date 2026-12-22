"""Cross-check saved CAPCOM movelist and Frame Data pages, without network access.

python3 -m tools.official_command_check official-frames.json commands --out derived

Each source row stays in the output, including moves absent from the other page.
Matching display icons is a source comparison, not native input or move verification.
"""
import argparse
from collections import Counter, defaultdict
import csv
import io
import json
from pathlib import Path
import re
import unicodedata

from .archive_io import digest, save
from .official_frames import BUTTONS, DIRECTIONS, OPERATORS, ROSTER, STYLES, _safe_cell, _slug


SCHEMA = 'footwork.official-command-check.v1'
URL = 'https://www.streetfighter.com/6/zh-hans/character/{slug}/movelist'
ICON_PATTERN = re.compile(r'\[([^\[\]]+\.[a-zA-Z0-9]+)\]')
SHA_PATTERN = re.compile(r'[0-9a-f]{64}')
KNOWN_ICONS = set(BUTTONS) | set(OPERATORS) | {'key-' + key for key in DIRECTIONS} | {
    'key-lc', 'key-dc', 'key-rc', 'key-circle'}
STRENGTH_ICON = re.compile(r'(?:icon_(?:punch|kick)|modern)_(l|m|h)\.png$', re.I)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def name_key(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def frame_family_name(name, section):
    """Recognize explicit frame-table variant decorations, preserving original names."""
    value = name_key(name)
    if section in ('Special Moves', 'Unique Attacks'):
        value = re.sub(r'^(?:l|m|h|od) +', '', value)
    if section == 'Super Arts':
        value = re.sub(r'^(?:sa[123]|ca) +(?:(?:l|m|h) +)?', '', value)
    if section == 'Common Moves':
        value = re.sub(r'^drive reversal \(while (?:blocking|recovering)\)(?=:)', 'drive reversal', value)
    value = re.sub(r' *\((?:\d+|charged|burst|lv\d+|backward|upward|forward)\)$', '', value)
    return value


def signature(parts):
    """Retain both literal display icon order and input punctuation.

    Human-readable instructions are recorded independently. A condition,
    punctuation or icon not parsed by the Frame Data importer cannot be
    treated as an equivalent command.
    """
    icons, syntax, fragments, unknown = [], [], [], []
    for kind, value in parts:
        if kind == 'icon':
            icons.append(value)
            syntax.append(('icon', value))
            if Path(value).stem.lower() not in KNOWN_ICONS:
                unknown.append(value)
        else:
            cleaned = ' '.join(value.split())
            if not cleaned:
                continue
            # Parenthesized text with words is displayed as a condition.
            # Parentheses surrounding input icons still belong to the syntax.
            if any(c.isalpha() or c.isdigit() for c in cleaned):
                fragments.append(cleaned)
            else:
                syntax.extend(('punctuation', char) for char in cleaned if not char.isspace())
    return dict(icons=icons, syntax=syntax, text_fragments=fragments, unknown_icons=unknown)


def movelist_input(value):
    parts = []
    end = 0
    previous = None
    for match in ICON_PATTERN.finditer(value):
        text = value[end:match.start()]
        if previous is not None:
            strength = STRENGTH_ICON.fullmatch(previous)
            if strength:
                text = re.sub(r'^\s*' + strength[1].upper() + r'\b', '', text, count=1)
        parts.extend((('text', text), ('icon', match[1])))
        end = match.end()
        previous = match[1]
    text = value[end:]
    strength = STRENGTH_ICON.fullmatch(previous or '')
    if strength:
        text = re.sub(r'^\s*' + strength[1].upper() + r'\b', '', text, count=1)
    parts.append(('text', text))
    return signature(parts)


def frame_input(branch):
    return signature(('icon', token['file']) if token.get('file') else ('text', token['value'])
                     for token in branch['tokens'])


def generic_compatible(left, right):
    """A generic punch/kick/attack display may list several strengths.

    This only creates an explicit, non-exact comparison between source
    strings; it cannot establish input support or the exact variant.
    """
    if left == right:
        return True
    for generic, specific in ((left, right), (right, left)):
        if generic == 'key-all.png' and re.fullmatch(r'modern_[lmh]\.png', specific):
            return True
        if generic in ('icon_punch.png', 'icon_kick.png') and re.fullmatch(
                re.escape(generic[:-4]) + r'_[lmh]\.png', specific):
            return True
    return False


def compare_signatures(movelist, frame, uncertain):
    a, b = movelist['syntax'], frame['syntax']
    if not movelist['icons'] or not frame['icons']:
        return 'input_missing'
    if uncertain or movelist['unknown_icons'] or frame['unknown_icons']:
        return 'unparsed_input'
    if a == b:
        return 'exact_icon_sequence'
    if (len(a) == len(b) and all(ka == kb and
            (generic_compatible(va, vb) if ka == 'icon' else va == vb)
            for (ka, va), (kb, vb) in zip(a, b))):
        return 'generic_strength_pattern'
    if movelist['icons'] == frame['icons']:
        return 'same_icons_different_grouping'
    return 'different_input'


def condition_text(value):
    # Only normalize typography and surrounding parentheses. Natural-language
    # paraphrases, timing windows and additional constraints stay unresolved.
    return name_key(value).strip(' ()')


def branch_comparison(command, frame, field, branch):
    parsed = frame_input(branch)
    conditions = list(dict.fromkeys(frame.get('conditions', []) + branch.get('conditions', [])))
    notes = [*command['input_display']['text_fragments'], command['note']]
    movelist_text = {condition_text(p) for text in notes
                     for p in re.findall(r'\([^()]+\)|[^()]+', text) if condition_text(p)}
    frame_text = {condition_text(p) for text in conditions + parsed['text_fragments']
                  for p in re.findall(r'\([^()]+\)|[^()]+', text) if condition_text(p)}
    return dict(field=field, command=branch['command'], conditions=conditions,
                input_display=parsed,
                input_comparison=compare_signatures(command['input_display'], parsed,
                                                      frame.get('command_uncertain', False)),
                condition_comparison='same_display_text' if movelist_text == frame_text else 'different_display_text',
                movelist_text_only=sorted(movelist_text-frame_text),
                frame_text_only=sorted(frame_text-movelist_text))


def candidate(command, frame):
    section = command['section']
    if section != frame['category']:
        return None
    key = name_key(command['name'])
    exact_name = key == name_key(frame['name'])
    family = not exact_name and key == frame_family_name(frame['name'], section)
    branches = [branch_comparison(command, frame, field, branch)
                for field, branch in (('primary', frame), ('alternate', frame.get('alternate'))) if branch]
    same_input = any(b['input_comparison'] == 'exact_icon_sequence' for b in branches)
    if not (exact_name or family or same_input):
        return None
    relation = ('same_name' if exact_name else 'frame_variant_name' if family else 'same_input_other_name')
    return dict(frame_row=frame['row'], source_sha256=frame['source_sha256'],
                frame_name=frame['name'], category=frame['category'], name_comparison=relation,
                branches=branches)


def status(candidates):
    direct = [b for c in candidates if c['name_comparison'] == 'same_name'
              for b in c['branches'] if b['input_comparison'] == 'exact_icon_sequence']
    if len(direct) > 1:
        return 'multiple_same_name_icon_candidates'
    if direct:
        return ('same_name_icon_sequence' if direct[0]['condition_comparison'] == 'same_display_text'
                else 'same_name_icon_sequence_text_differs')
    if any(c['name_comparison'] == 'same_name' for c in candidates):
        return 'same_name_input_differs_or_unparsed'
    if any(c['name_comparison'] == 'frame_variant_name' for c in candidates):
        return 'frame_variant_candidates'
    return 'same_input_other_name_candidates' if candidates else 'no_candidate'


def command_pages(root, slug):
    """Trust a two-tab capture only when the receipt and both saved JSONs agree."""
    path = root/(slug+'.json')
    if not path.is_file():
        return None
    receipt_bytes = path.read_bytes()
    info = json.loads(receipt_bytes)
    url = URL.format(slug=slug)
    require(isinstance(info, dict) and info.get('url') == url and
            type(info.get('started')) is int and info['started'] > 0,
            f'invalid movelist receipt identity {path}')
    require(type(info.get('format')) is int and info['format'] == 2,
            f'movelist receipt requires format 2 (input and note icons) {path}')
    pages = {}
    for style in STYLES:
        source = root/style/(slug+'.json')
        raw = source.read_bytes()
        source_sha = digest(raw)
        require(info.get(style) == source_sha, f'movelist source SHA mismatch {source}')
        page = json.loads(raw)
        require(isinstance(page, dict) and page.get('url') == url and page.get('style') == style,
                f'movelist source identity mismatch {source}')
        rows = page.get('rows')
        require(isinstance(rows, list) and rows, f'empty movelist source {source}')
        for row in rows:
            require(isinstance(row, dict) and all(isinstance(row.get(k), str)
                    for k in ('name','section','input','note')) and row['name'].strip()
                    and row['section'].strip() and row['input'].strip(),
                    f'invalid movelist row or empty input {source}')
        pages[style] = dict(slug=slug, character_id=ROSTER[slug], style=style,
                            source_url=url, source_file=f'{style}/{slug}.json',
                            source_sha256=source_sha, receipt_sha256=digest(receipt_bytes),
                            capture_started_ms=info['started'], format=info['format'],
                            row_count=len(rows), rows=rows)
    return pages


def frame_index(data):
    require(data.get('schema') == 'footwork.official-frames.v1', 'unsupported frame schema')
    pages, by_sha, rows, seen = {}, {}, defaultdict(list), set()
    for page in data['pages']:
        key = page['slug'], page['style']
        sha = page['source_sha256']
        require(key[0] in ROSTER and page['character_id'] == ROSTER[key[0]] and key[1] in STYLES
                and isinstance(sha, str) and SHA_PATTERN.fullmatch(sha)
                and key not in pages and sha not in by_sha
                and _slug(page['source_url']) == key[0], 'invalid or duplicate frame page identity')
        pages[key], by_sha[sha] = page, key
    for row in data['rows']:
        key = row['slug'], row['style']
        sha, number = row['source_sha256'], row['row']
        require(by_sha.get(sha) == key and row['character_id'] == pages[key]['character_id']
                and type(number) is int and number > 0 and (sha, number) not in seen,
                'frame row disagrees with its source page')
        rows[key].append(row)
        seen.add((sha, number))
    for key, page in pages.items():
        require(type(page['row_count']) is int and page['row_count'] > 0 and
                sorted(row['row'] for row in rows[key]) == list(range(1, page['row_count']+1)),
                'frame page row count/indices disagree')
    return pages, rows


def audit(data, commands_root):
    pages, frames = frame_index(data)
    commands_root = Path(commands_root)
    require(commands_root.is_dir(), 'movelist source directory missing')
    expected = {(slug, style) for slug in ROSTER for style in STYLES}
    page_reports, move_rows, frame_rows = [], [], []
    errors = []
    for slug in sorted(ROSTER):
        try:
            commands = command_pages(commands_root, slug)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            commands = None
            errors.append({'slug':slug,'error':str(exc)})
        for style in STYLES:
            key = slug, style
            frame_page = pages.get(key)
            move_page = commands[style] if commands else None
            page_report = dict(slug=slug, character_id=ROSTER[slug], style=style,
                               frame=frame_page,
                               movelist={k:v for k,v in move_page.items() if k!='rows'} if move_page else None,
                               frame_row_count=len(frames[key]),
                               movelist_row_count=move_page['row_count'] if move_page else 0)
            page_reports.append(page_report)
            inverse = defaultdict(list)
            for index, raw in enumerate(move_page['rows'] if move_page else (), 1):
                move = dict(**raw, slug=slug, character_id=ROSTER[slug], style=style,
                            row=index, source_sha256=move_page['source_sha256'],
                            source_url=move_page['source_url'],
                            input_display=movelist_input(raw['input']),
                            note_display=movelist_input(raw['note']))
                candidates = [c for row in frames[key] if (c := candidate(move, row)) is not None]
                move['candidates'] = candidates
                move['status'] = status(candidates) if frame_page else 'frame_page_missing'
                move_rows.append(move)
                for c in candidates:
                    inverse[c['frame_row']].append(dict(movelist_row=index, source_sha256=move['source_sha256'],
                                                       name=move['name'], section=move['section'],
                                                       input=move['input'], note=move['note'],
                                                       name_comparison=c['name_comparison'], branches=c['branches']))
            for frame in frames[key]:
                candidates = inverse[frame['row']]
                frame_rows.append(dict(**frame, candidates=candidates,
                    status=(status(candidates) if move_page else 'movelist_page_missing')))
    complete = all(p['frame'] is not None and p['movelist'] is not None for p in page_reports) and not errors
    return dict(schema=SCHEMA, complete=complete, expected_pages=len(expected),
                scope='Public display source comparison only: no native input, move identity, action, timing, contact, or game build is verified. Family and input-only candidates are not exact row matches.',
                scope_notes=['Movelist receipts require format 2, which records visible note icons separately from the main command. Supplementary commands in notes remain contextual evidence.',
                             'Neither source is assumed to enumerate the other. Unmatched normal moves, assisted combos, alternate inputs and condition variants are retained.',
                             'Exact icon sequence compares literal icon filenames and punctuation; agreement of conditions compares displayed text only.'],
                source_errors=errors, pages=page_reports, movelist_rows=move_rows, frame_rows=frame_rows,
                summary=dict(frame_pages=len(pages), movelist_pages=sum(p['movelist'] is not None for p in page_reports),
                             movelist_rows=len(move_rows), frame_rows=len(frame_rows),
                             movelist_status=dict(Counter(r['status'] for r in move_rows)),
                             frame_status=dict(Counter(r['status'] for r in frame_rows))))


def write_csv(path, rows, columns):
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_safe_cell(json.dumps(row.get(k), ensure_ascii=False, separators=(',', ':'))
                                    if isinstance(row.get(k), (list, dict)) else row.get(k))
                         for k in columns])
    save(path, buffer.getvalue().encode('utf-8-sig'))


def export(result, output):
    output.mkdir(parents=True, exist_ok=True)
    save(output/'official-command-check.json', (json.dumps(result, ensure_ascii=False, indent=2)+'\n').encode())
    prefix = ('slug','character_id','style','row','source_sha256','name','status')
    write_csv(output/'official-command-check.csv', result['movelist_rows'],
              prefix+('section','source_url','input','note','input_display','note_display','candidates'))
    write_csv(output/'frame-command-check.csv', result['frame_rows'],
              prefix+('category','command','conditions','tokens','alternate','command_uncertain','raw','candidates'))
    write_csv(output/'pages.csv', result['pages'],
              ('slug','character_id','style','frame_row_count','movelist_row_count','frame','movelist'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('frames', type=Path)
    parser.add_argument('commands', type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--require-complete', action='store_true',
                        help='require every purchased character and both verified source pages; unmatched rows remain reportable')
    args = parser.parse_args()
    raw = args.frames.read_bytes()
    result = audit(json.loads(raw), args.commands)
    result['frame_export_sha256'] = digest(raw)
    export(result, args.out)
    print(json.dumps(result['summary'], ensure_ascii=False))
    if result['source_errors'] or (args.require_complete and not result['complete']):
        raise SystemExit('Incomplete or invalid source acquisition; see official-command-check.json')


if __name__ == '__main__':
    main()
