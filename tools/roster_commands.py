"""Ground command probes from the local classic command catalog.

Recipe targets and grouped candidates remain hypotheses until observed. Each concrete
input is probed once per starting condition, even when several actions share it.
"""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations, product
import json
from pathlib import Path
import re


CATALOG = Path(__file__).resolve().parents[1] / 'reframework/data/FootworkCoach/command_candidates.json'
DIRECTIONS = {'1': 10, '2': 2, '3': 6, '4': 8, '5': 0, '6': 4, '7': 9, '8': 1, '9': 5}
BUTTONS = {'LP': 16, 'MP': 32, 'HP': 64, 'LK': 128, 'MK': 256, 'HK': 512}
BUTTON_ORDER = tuple(BUTTONS)
MOTIONS = {'236', '214', '623', '421', '63214', '41236', '236236', '214214', '22'}
CHARGES = {'[4]6': ('4', '6'), '[2]8': ('2', '8'), '[4]646': ('4', '646')}
SYSTEM_COMMANDS = {'DI', '6+DI', 'DRC', 'RAW DR', 'DP', 'Parry', 'LP+MP+HP+LK+MK+HK'}
THROWS = {'Throw', '4+THROW', '6+THROW', '1+THROW', '2+THROW', '3+THROW', '2+Throw'}
COMMAND = re.compile(r'(?:(\[\d\]\d+|\d+)\+)?([A-Z]+(?:\+[A-Z]+)*)\Z')


@lru_cache(maxsize=1)
def _catalog():
    return json.loads(CATALOG.read_bytes())['characters']


def purchased_characters(roster):
    """Use an archive roster, rather than the larger reference catalog."""
    return tuple(sorted(int(cid) for cid in roster['characters'] if cid != 'common'))


def _button_options(button):
    if button in BUTTONS:
        return [(button,)]
    if button in ('P', 'PP', 'PPP', 'K', 'KK', 'KKK'):
        pool = BUTTON_ORDER[:3] if button[0] == 'P' else BUTTON_ORDER[3:]
        return list(combinations(pool, len(button)))
    return []


def _buttons(notation):
    options = [_button_options(button) for button in notation.split('+')]
    if any(not group for group in options):
        return ()
    result = set()
    for groups in product(*options):
        parts = tuple(button for group in groups for button in group)
        if len(set(parts)) == len(parts):
            result.add(tuple(button for button in BUTTON_ORDER if button in parts))
    return tuple(sorted(result, key=lambda p: sum(BUTTONS[k] for k in p)))


def _motion_steps(motion, key):
    if motion in CHARGES:
        charge, release = CHARGES[motion]
        steps = [[DIRECTIONS[charge], 60]]
        sequence = release
    elif motion == '360':
        # A forward-to-back rotation ending up+button uses the pre-jump window.
        # Keep each direction short enough to avoid an unintended airborne press.
        sequence = '6321478'
        steps = []
    else:
        sequence = motion
        steps = []
    if not sequence:
        return [[key, 2]]
    for i, direction in enumerate(sequence):
        if i and direction == sequence[i - 1]:
            steps.append([0, 2])
        mask = DIRECTIONS[direction]
        if i == len(sequence) - 1:
            mask |= key
        steps.append([mask, 1 if motion == '360' else 2])
    return steps


def _classify(action, notation):
    if notation is None:
        return 'unknown', ()
    if notation.startswith('>'):
        return 'followup', ()
    if notation.startswith('j.'):
        return 'airborne', ()
    if notation in SYSTEM_COMMANDS or action >= 1400:
        return 'system', ()
    if notation in THROWS:
        # Approach from the center starting positions with a short release before
        # the throw button. Collision/range and character-specific conditions
        # still require live validation.
        direction = DIRECTIONS[notation[0]] if '+' in notation else 0
        return 'ground', ((notation.upper(), [[4, 43], [0, 10], [direction | 144, 2]]),)
    match = COMMAND.fullmatch(notation)
    if not match:
        return ('conditional' if notation in ('N', 'Normal', '6', '4', '8', '2', '44', '66')
                else 'unknown'), ()
    motion, button_notation = match.groups()
    motion = motion or ''
    buttons = _buttons(button_notation)
    if not buttons:
        return 'unknown', ()
    # Unannotated single-button entries in special action ranges frequently
    # belong to stance or super follow-ups. They need a preceding action.
    if motion in ('', '2') and all(len(group) == 1 for group in buttons):
        return ('normal' if action < 850 else 'conditional'), ()
    if motion in ('1', '3', '4', '6', '7', '8', '9') and all(len(group) == 1 for group in buttons):
        if action >= 850:
            return 'conditional', ()
    elif motion not in MOTIONS and motion not in CHARGES and motion not in {'', '1', '2', '3', '4', '6', '7', '8', '9', '360'}:
        # 720 and unusual raw direction strings require a verified buffer/setup.
        return 'conditional', ()
    if not (600 <= action < 1400):
        return 'system', ()
    concrete = []
    for group in buttons:
        key = sum(BUTTONS[button] for button in group)
        name = '+'.join(([motion] if motion else []) + list(group))
        concrete.append((name, _motion_steps(motion, key)))
    return 'ground', tuple(concrete)


@lru_cache(maxsize=None)
def _plans(character):
    actions = _catalog()[str(character)]['actions']
    groups = {}
    categories = {}
    for index, entry in sorted(actions.items(), key=lambda row: int(row[0])):
        action = int(index)
        category, plans = _classify(action, entry['classic'])
        categories[action] = category
        for notation, steps in plans:
            key = f'roster-{character}-{notation}'
            if key not in groups:
                groups[key] = (steps, set())
            previous, targets = groups[key]
            assert steps == previous
            targets.add(action)
    return groups, categories


def recipes(character, slot=2):
    """Return special-trial compatible plans with deterministic candidate IDs."""
    character = int(character)
    if slot not in (1, 2):
        raise ValueError('invalid player slot')
    groups, _ = _plans(character)
    result = {}
    for name, (steps, targets) in sorted(groups.items()):
        target = min(targets)
        tail = 450 if any(action >= 1190 for action in targets) or 'THROW' in name else 150
        result[name] = dict(kind='special', slot=slot, name=name, target=target,
                            command=[step.copy() for step in steps], tail=tail)
    return result


def candidates(character, name):
    """Return all source candidate IDs matching a concrete input recipe."""
    group = _plans(int(character))[0].get(name)
    return tuple(sorted(group[1])) if group is not None else ()


def inventory(character):
    """Return classifications for every action present in the command source."""
    return dict(_plans(int(character))[1])


REFERENCE = CATALOG.with_name('move_reference.json')


@lru_cache(maxsize=1)
def _move_reference():
    return json.loads(REFERENCE.read_bytes())['moves']


def reference_gaps(roster):
    """Cross-check simple ground inputs only, without inventing runtime IDs."""
    names = {entry['name']: int(cid) for cid, entry in roster['characters'].items() if cid != 'common'}
    covered = {cid: {tuple(map(tuple, plan['command'])) for plan in recipes(cid).values()}
               for cid in names.values()}
    moves = _move_reference()
    for move in moves:
        fighter = re.sub('[^a-z]', '', move['character'].lower())
        cid = names.get(fighter)
        if cid is None or move['group'] != 'normal':
            continue
        notation = move['raw'].get('numCmd') or ''
        match = re.fullmatch(r'(3|4|6|236|214|623|421|22|41236|63214|236236|214214)([LMH][PK]|[PK]{1,3})', notation)
        if not match:
            continue
        direction, buttons = match.groups()
        for group in _buttons(buttons):
            command = _motion_steps(direction, sum(BUTTONS[button] for button in group))
            if tuple(map(tuple, command)) not in covered[cid]:
                yield dict(character=cid, name=move['key'], notation=notation, command=command)


def reference_recipes(character):
    """Return probes without target IDs. These never count as confirmed matches."""
    cid = int(character)
    roster = {'characters': {str(cid): {'name': _catalog()[str(cid)]['name'].lower()}}}
    plans = {}
    for gap in reference_gaps(roster):
        seq = gap['command']
        name = f"reference-{cid}-{gap['notation']}-{seq[-1][0]}"
        tail = 450 if len(seq) >= 6 else 150
        plans[name] = dict(kind='special', slot=2, name=name, command=seq, tail=tail)
    return plans


def summarize(roster):
    summary = {}
    for cid in purchased_characters(roster):
        groups = inventory(cid)
        summary[str(cid)] = dict(name=roster['characters'][str(cid)]['name'],
                                 recipes=len(recipes(cid)),
                                 classifications=dict(Counter(groups.values())))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('roster', type=Path, help='archive derived/roster.json')
    parser.add_argument('--character', type=int)
    parser.add_argument('--gaps', action='store_true', help='list ground inputs missing from the candidate catalog')
    args = parser.parse_args()
    roster = json.loads(args.roster.read_bytes())
    if args.gaps:
        print(json.dumps([row for row in reference_gaps(roster)
                          if args.character is None or row['character'] == args.character], ensure_ascii=False, indent=2))
        return
    if args.character is not None:
        if args.character not in purchased_characters(roster):
            parser.error('character is absent from the purchased archive roster')
        plans = recipes(args.character)
        print(json.dumps({name: dict(plan, candidates=candidates(args.character, name))
                          for name, plan in plans.items()}, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(summarize(roster), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
