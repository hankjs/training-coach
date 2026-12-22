"""Additional modern Ingrid command probes for normal-form training.

Source inputs: bundled command_candidates and move_reference, and the matching
SF6_Tools Ingrid command_display routes (easy/sprt), revision c7c72b6eef.
The attack masks L=16, SP=32, M=128, H=256 match the local input executor.
The documented source conditions establish candidate recipes. Timings and Sun
Crest acquisition still require readback in the recorded training segment.
"""
from itertools import combinations

if __package__:
    from .roster_commands import DIRECTIONS, _motion_steps
else:
    from roster_commands import DIRECTIONS, _motion_steps


L, SP, M, H = 16, 32, 128, 256
ATTACKS = {'l': L, 'm': M, 'h': H}
OD_BUTTONS = tuple(('+'.join(keys), ATTACKS[keys[0]] + ATTACKS[keys[1]])
                   for keys in combinations(ATTACKS, 2))
FLARE_LIGHT = (969, 970, 971, 972, 973)
FLARE_HEAVY = (986, 990, 995)
FLARE_OD = (1002, 1003, 1004)
BURST_LIGHT = (1021, 1023, 1025, 1027, 1029, 1081, 1082, 1083, 1084, 1085)
BURST_MEDIUM = (1036, 1071, 1087)
BURST_HEAVY = (1037, 1038, 1072, 1073, 1088, 1089)
BURST_OD = (1051, 1052, 1053, 1074, 1075, 1076, 1091, 1092, 1093)


def _hold(mask, frames):
    """Split a continuous held input into bounded executor steps."""
    return [[mask, min(60, frames - offset)] for offset in range(0, frames, 60)]


def _stock_setup(count):
    # Unheld LP Sun Flare completes in 48 frames. Include recovery/release time
    # before the following attempt; the count describes intended crests.
    return [[mask, frames] for _ in range(count) for mask, frames in ((42, 2), (0, 56))]


def _jump(direction):
    # Only neutral and forward jumps support the special according to move_reference.
    # A 22-frame prefix also lands within the latest first projectile window.
    return [[DIRECTIONS[direction], 3], [0, 19]]


def _groups():
    result = {}

    def add(name, targets, command, tail=150):
        name = 'ingrid-ext-' + name
        assert name not in result
        result[name] = (tuple(sorted(set(targets))), command, tail)

    # Motion alternatives documented by the sprt profile.
    for label, key in ATTACKS.items():
        add('236-' + label, (dict(l=944, m=945, h=946)[label],), _motion_steps('236', key))
        flare = FLARE_LIGHT if label == 'l' else (986,) if label == 'm' else FLARE_HEAVY
        add('214-' + label, flare, _motion_steps('214', key))
        add('22-' + label, (1101,), _motion_steps('22', key))
    for label, mask in OD_BUTTONS:
        add('236-' + label, (949,), _motion_steps('236', mask))
        add('214-' + label, FLARE_OD, _motion_steps('214', mask))
        add('22-' + label, (1102,), _motion_steps('22', mask))
    for direction, target in (('4', 962), ('6', 963), ('2', 964)):
        add(direction + '-lmh', (target,), [[DIRECTIONS[direction] + L + M + H, 2]])

    # Held SP changes Sun Shot strength; held back+SP changes projectile travel.
    add('sp-hold-24', (905,), _hold(SP, 24))
    add('4sp-hold-24', (906,), _hold(8 + SP, 24))

    # The move reference lists 23/85/131-frame LP Sun Flare hold thresholds.
    # Hold past each threshold to probe the continuation independently.
    for duration in (30, 95, 145):
        add('1sp-hold-' + str(duration), (975, 976, 977, 980), _hold(10 + SP, duration))

    # Probe crest-conditioned branches with a deterministic stock-build input.
    # Actual stock counts still need independent native readback.
    for stock in (1, 2):
        prefix = _stock_setup(stock)
        add(f'stock{stock}-3sp', FLARE_HEAVY, prefix + [[6 + SP, 2]])
        add(f'stock{stock}-214-l+m', FLARE_OD, prefix + _motion_steps('214', L + M))

    # Documented jump frame windows: light Solar Burst 17-33, other strengths
    # 13-37; a late activation from frame 30 may have no projectile.
    for direction in ('8', '9'):
        aerial = _jump(direction)
        for label, mask, targets in (('4sp', 8 + SP, BURST_LIGHT),
                                     ('sp', SP, BURST_MEDIUM),
                                     ('6sp', 4 + SP, BURST_MEDIUM + BURST_HEAVY)):
            add(f'j{direction}-{label}', targets, aerial + [[mask, 2]])
        for label, key in ATTACKS.items():
            targets = BURST_LIGHT if label == 'l' else BURST_MEDIUM if label == 'm' else BURST_MEDIUM + BURST_HEAVY
            add(f'j{direction}-214-{label}', targets, aerial + _motion_steps('214', key))
        for label, mask in OD_BUTTONS:
            add(f'j{direction}-214-{label}', BURST_OD, aerial + _motion_steps('214', mask))
        for label, key, action in (('l', L, 650), ('m', M, 651), ('h', H, 655)):
            add(f'j{direction}-{label}', (action,), [[DIRECTIONS[direction], 3], [0, 9], [key, 2]])
        for stock in (1, 2):
            prefix = _stock_setup(stock) + aerial
            add(f'stock{stock}-j{direction}-6sp', BURST_MEDIUM + BURST_HEAVY, prefix + [[4 + SP, 2]])
            add(f'stock{stock}-j{direction}-214-l+m', BURST_OD, prefix + _motion_steps('214', L + M))

    # Forward/back unique attacks and followups with source-confirmed preceding
    # attacks. These cancel intervals are candidates, so probe three offsets.
    # A complete neutral heavy whiff can be compared with the classic normal.
    add('5-618', (618,), [[H, 2]])
    for direction, key, target in (('6', M, 661), ('6', H, 663), ('4', M, 670), ('4', H, 674), ('3', H, 643)):
        add(f'{direction}-{target}', (target,), [[DIRECTIONS[direction] + key, 2]])
    for delay in (8, 16, 24):
        add(f'670-to-671-delay{delay}', (671,), [[8 + M, 2], [0, delay], [M, 2]])
        add(f'674-to-675-delay{delay}', (675,), [[8 + H, 2], [0, delay], [H, 2]])
        add(f'j9-655-to-656-delay{delay}', (656,), [[5, 3], [0, 4], [H, 2], [0, delay], [H, 2]])

    # Near standing Ken, from the native center reset (-1.5, 1.5).
    # Previously measured forward walking: first frame 0.011699, then 0.047/F.
    # Walk 37/48F gives a predicted starting gap of 1.2963/0.7793. Single
    # attacks hit at nearby measured gaps, 670 on frame 8 with 11F hitstop,
    # and 674 on frame 13 with 13F hitstop. Press again at elapsed 20/27F,
    # the first resumed action frame in those captures. The new contact
    # and followup still need native observation.
    add('670-to-671-close', (671,), [[4, 37], [0, 16], [8 + M, 2], [0, 18], [M, 2]])
    add('674-to-675-close', (675,), [[4, 48], [0, 16], [8 + H, 2], [0, 25], [H, 2]])

    # Modern manual super alternatives from the sprt profile.
    for input_motion, button, target in (('236236', L, 1200), ('214214', M, 1217), ('236236', H, 1287)):
        targets = {1200: (1200, 1201, 1202),
                   1217: (1217, 1218, 1219),
                   1287: (1287, 1296)}[target]
        add(f'sa-{target}-motion', targets, _motion_steps(input_motion, button), tail=450)
    return result


def recipes(slot=1):
    if slot not in (1, 2):
        raise ValueError('invalid player slot')
    return {name: dict(kind='special', slot=slot, name=name, target=targets[0],
                       command=command, tail=tail)
            for name, (targets, command, tail) in _groups().items()}


def candidates(name):
    row = _groups().get(name)
    return row[0] if row else ()


def pending():
    """Source-confirmed commands needing a different native precondition."""
    return {
        'auto_button_mapping': (600, 605, 606, 627, 636, 637, 652, 653, 654, 912, 914,
                                949, 1002, 1003, 1004, 1091, 1092, 1093, 1227),
        'dark_ingrid_setup': (1310, 1314, 1317),
        # The source establishes the taunt prerequisite. IDs of individual
        # Monoid actions/transformations still need to be observed.
        'monoid_setup': (1497,),
        'unresolved_context': (1465, 1479, 1480, 1481, 1492),
    }
