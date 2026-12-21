import copy
import json
import unittest
from pathlib import Path

from tools.compile_curriculum import compile_curriculum, identity, notation

ROOT = Path(__file__).resolve().parents[1]


class CurriculumTests(unittest.TestCase):
    def fixture(self):
        row = {'moveName': 'Jab', 'numCmd': '5LP', 'moveType': 'normal', 'startup': 4,
               'onBlock': -3, 'ezCmd': 'L', 'xx': ['sp']}
        frames = {'A.K.I.': {'moves': {'normal': {'Jab': row}, 'Install': {'Jab': dict(row, startup=3)}}, 'stats': {}},
                  'Arjun': {'moves': {'normal': {'Jab': dict(row)}}, 'stats': {}}}
        commands = {'characters': {'13': {'name': 'AKI', 'actions': {'600': {'classic': 'LP', 'motion': '弱', 'support': 'classic_modern'}}}}}
        return frames, commands

    def test_canonical_character_identity_ignores_only_punctuation_and_case(self):
        self.assertEqual(identity('A.K.I.'), identity('AKI'))
        self.assertEqual(identity('Chun-Li'), identity('ChunLi'))
        self.assertNotEqual(identity('JP'), identity('Jamie'))

    def test_notation_links_are_exact_and_charge_and_followups_are_preserved(self):
        self.assertEqual(notation('LP'), '5LP')
        self.assertEqual(notation('2 + LP'), '2LP')
        self.assertEqual(notation('[4]6+LP'), '[4]6LP')
        self.assertNotEqual(notation('[4]6LP'), notation('46LP'))
        for value in ['>LP', '5MP > LK', '236P', 'LP (hold)', '4 or 6+MK', 'Normal']:
            self.assertIsNone(notation(value))

    def test_all_states_are_kept_and_notation_duplicates_remain_ambiguous(self):
        f, c = self.fixture()
        out = compile_curriculum(f, c, {})
        self.assertEqual(len(out['characters']['aki']['action_links']['600']['moves']), 2)
        self.assertEqual(out['coverage']['ambiguous_action_links'], 1)
        self.assertEqual(out['characters']['aki']['states'], ['Install', 'normal'])

    def test_missing_command_character_still_has_full_reference_without_invented_id(self):
        f, c = self.fixture()
        out = compile_curriculum(f, c, {})
        self.assertEqual(out['coverage']['missing_command_characters'], ['Arjun'])
        self.assertIsNone(out['characters']['arjun']['character_id'])
        self.assertEqual(len(out['characters']['arjun']['moves']), 1)
        self.assertNotIn('34', out['by_id'])

    def test_conditional_frames_are_never_evaluated(self):
        f, c = self.fixture()
        f['Arjun']['moves']['normal']['Jab'].update(startup='4(5)', onBlock='-3(-7)')
        row = compile_curriculum(f, c, {})['characters']['arjun']['moves'][0]
        self.assertIsNone(row['startup'])
        self.assertIsNone(row['on_block'])
        self.assertEqual(row['raw_startup'], '4(5)')
        self.assertFalse(row['runtime_verified'])
        self.assertFalse(row['executable'])

    def test_active_and_recovery_preserve_conditional_expressions(self):
        f, c = self.fixture()
        f['Arjun']['moves']['normal']['Jab'].update(active='3(2)4', recovery='15(18)')
        row = compile_curriculum(f, c, {})['characters']['arjun']['moves'][0]
        self.assertIsNone(row['active'])
        self.assertIsNone(row['recovery'])
        self.assertEqual(row['raw_active'], '3(2)4')
        self.assertEqual(row['raw_recovery'], '15(18)')

    def test_modern_motion_route_is_retained_and_source_conflicts_are_visible(self):
        f, c = self.fixture()
        out = compile_curriculum(f, c, {})
        row = out['characters']['aki']['moves'][0]
        self.assertEqual(row['modern_routes'], ['弱'])
        self.assertEqual(row['modern_status'], 'listed')
        c['characters']['13']['actions']['600']['support'] = 'classic_only'
        self.assertEqual(compile_curriculum(f, c, {})['characters']['aki']['moves'][0]['modern_status'], 'conflict')

    def test_real_snapshot_preserves_every_character_state_move_and_link_target(self):
        frames = json.loads((ROOT / 'data/vendor/FAT/SF6FrameData.json').read_text())
        lock = json.loads((ROOT / 'data/vendor/sources.snapshot.json').read_text())
        commands = {'characters': {}}
        for spec in lock['files']:
            if 'character_id' not in spec:
                continue
            raw = json.loads((ROOT / 'data/vendor' / spec['local']).read_text())
            actions = {aid: {'classic': (row.get('classic_command') or {}).get('display'),
                             'modern': (row.get('simple_command') or {}).get('display'),
                             'motion': (row.get('motion_command') or {}).get('display'), 'support': row.get('control_support')}
                       for aid, row in raw.items() if aid.isdigit()}
            commands['characters'][spec['character_id']] = {'name': spec['character'], 'actions': actions}
        out = compile_curriculum(frames, commands, lock['sources'])
        self.assertEqual(len(out['characters']), len(frames))
        self.assertEqual(sum(len(c['moves']) for c in out['characters'].values()),
                         sum(len(g) for c in frames.values() for g in c['moves'].values()))
        for c in out['characters'].values():
            ids = {r['id'] for r in c['moves']}
            for link in c['action_links'].values():
                self.assertTrue(set(link['moves']) <= ids)
                self.assertFalse(link['runtime_verified'])
        self.assertEqual(out['coverage']['verified_counter_pairs'], 0)

    def test_duplicate_character_aliases_are_rejected(self):
        f, c = self.fixture()
        f['AKI'] = copy.deepcopy(f['A.K.I.'])
        with self.assertRaises(ValueError):
            compile_curriculum(f, c, {})


if __name__ == '__main__':
    unittest.main()
