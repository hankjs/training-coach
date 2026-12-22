"""Plan bounded training inputs from the visible official command table.

A source row is a hypothesis. Only per-frame readback proves an input, and
the resulting action still needs independent identification.
"""
import argparse
from collections import Counter
import json
from itertools import combinations
from pathlib import Path
import re

from .roster_commands import BUTTONS, DIRECTIONS, CHARGES, MOTIONS, _buttons, _motion_steps

MODERN = {'L':16, 'M':128, 'H':256, 'SP':32}
MOTIONS_ALLOWED = MOTIONS | set(CHARGES) | {'','1','2','3','4','5','6','360'}
JUMPS = {'(During a jump) ': '789', '(During a forward jump) ': '9',
         '(During a backward jump) ': '7', '(During a neutral jump) ': '8',
         '(During a neutral or forward jump) ': '89'}
GROUPS = {'Special Moves', 'Super Arts', 'Unique Attacks', 'Normal Moves'}


def expand(style, text):
    """Concrete notation only. Never infer assist, combo or hold timing."""
    if text=='5 / 6+SP+H':
        for direction in '56':
            yield from expand(style,direction+'+SP+H')
        return
    jumps = ''
    for prefix, directions in JUMPS.items():
        if text.startswith(prefix):
            jumps, text = directions, text[len(prefix):]
            break
    match = re.fullmatch(r'(?:(\[\d\]\d+|\d+)\+)?([A-Z]+(?:\+[A-Z]+)*)',text)
    if not match:
        return
    motion, buttons = match[1] or '', match[2]
    if motion not in MOTIONS_ALLOWED or (jumps and motion in CHARGES):
        return
    if style=='modern':
        parts=buttons.split('+')
        if buttons=='ATK+ATK':
            groups=combinations(('L','M','H'),2)
        elif len(set(parts))!=len(parts) or not all(b in MODERN for b in parts):
            return
        else:
            groups=[parts]
        keys=MODERN
    elif style=='classic':
        if len(buttons.split('+'))>3:
            return
        groups=_buttons(buttons)
        keys=BUTTONS
    else:
        return
    for group in groups:
        if not 1<=len(group)<=3:
            continue
        for jump in jumps or ['']:
            label=('j'+jump+'-' if jump else '')+(motion+'+' if motion else '')+'+'.join(group)
            steps=([[DIRECTIONS[jump],3],[0,9]] if jump else [])
            steps+=_motion_steps(motion,sum(keys[k] for k in group))
            yield label,steps+[[0,1]]


def command(style, label):
    if not isinstance(label,str) or len(label)>40:
        raise ValueError('bad input label')
    text=label[3:] if label.startswith(('j7-','j8-','j9-')) else label
    for name,steps in expand(style,('(During a jump) ' if text!=label else '')+text):
        if name==label:
            return steps
    raise ValueError('unsupported input '+label)


def routes(data):
    records={}
    deferred=[]
    styles=set()
    for row in data['rows']:
        cid,style=row['character_id'],row['style']
        if not cid or style not in ('modern','classic'):
            continue
        styles.add((cid,style))
        if row['category'] not in GROUPS:
            continue
        for field,source in [('primary',row),('alternate',row.get('alternate'))]:
            if not source:
                continue
            ref={k:row[k] for k in ('source_sha256','row','category','name')}
            conditions=list(dict.fromkeys(row.get('conditions',[])+source.get('conditions',[])))
            ref.update(field=field,notation=source['command'],conditions=conditions)
            text=source['command']
            if len(conditions)==1 and conditions[0]+' ' in JUMPS and not text.startswith(conditions[0]):
                text=conditions[0]+' '+text
            blocked=any(c+' ' not in JUMPS for c in conditions) or len(conditions)>1
            options=[] if row.get('command_uncertain') or blocked else list(expand(style,text))
            if not options:
                deferred.append(dict(ref,character=cid,style=style))
            for label,steps in options:
                key=(cid,style,label)
                rec=records.setdefault(key,dict(character=cid,style=style,label=label,steps=steps,sources=[]))
                rec['sources'].append(ref)
    # Test direction variants even where CAPCOM lists only a generic normal.
    # Never assign a named move to a probe based solely on shared buttons.
    for cid,style in sorted(styles):
        for direction in ('1+','3+','4+','6+','j7-','j8-','j9-'):
            for button in (BUTTONS if style=='classic' else ('L','M','H')):
                label=direction+button
                records.setdefault((cid,style,label),dict(character=cid,style=style,label=label,
                                   steps=command(style,label),sources=[]))
    return dict(routes=[records[k] for k in sorted(records)],deferred=deferred)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('official',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    result=routes(json.loads(args.official.read_bytes()))
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(len(result['routes']),'candidate inputs,',len(result['deferred']),'deferred references',
          Counter(r['style'] for r in result['routes']))


if __name__=='__main__':
    main()
