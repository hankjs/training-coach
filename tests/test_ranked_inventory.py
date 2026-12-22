"""Offline synthetic fixtures for the ranked inventory CLI."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.ranked_inventory import inventory


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode()


def page(mode=1, candidate='SYNTHETIC', availability='available'):
    item = {
        'battleTypeId': mode,
        'a': {'fighterId': 'FAKE-A', 'name': 'Synthetic A', 'characterId': 32, 'mr': 2200},
        'b': {'fighterId': 'FAKE-B', 'name': 'Synthetic B', 'characterId': 10, 'mr': 2100},
        'games': [{'replayId': candidate, 'aCharacterId': 32, 'bCharacterId': 10,
                   'playedAt': '2026-01-01T00:00:00Z', 'availability': availability}]
    }
    flight = 'a:' + json.dumps({'sets': [item]}) + '\n'
    return ('<script>self.__next_f.push(' + json.dumps([1, flight]) + ')</script>').encode()


def report(replay='SYNTHETIC', both_tracks=True):
    players = [
        {'player': 1, 'actions': [[1, 900, 3]], 'inputs': [[1, 32]], 'hp': [[1, 10000]]},
        {'player': 2, 'actions': [[1, 1, 3]], 'inputs': [[1, 0]] if both_tracks else []}
    ]
    return {
        'schemaVersion': 1, 'kind': 'sfstats-replay-review', 'replayId': replay,
        'timing': 'estimated-60fps', 'truncated': False, 'sampleCount': 4,
        'actions': {'semantics': 'observed-action-ids', 'events': [], 'characters': {'1': 32, '2': 10}},
        'inputs': {'semantics': 'observed-input-transitions', 'events': []},
        'timeline': {'version': 1, 'rounds': [{'round': 0, 'startFrame': 1, 'endFrame': 4}],
                     'players': players, 'available': {'simFrames': True}, 'truncated': False}
    }


class RankedInventoryTests(unittest.TestCase):
    def test_site_candidate_without_report_or_character_rank(self):
        row = inventory([page()], [])['matches'][0]
        self.assertTrue(row['ranked'])
        self.assertEqual(row['character_ids'], [32, 10])
        self.assertEqual(row['metadata'][0]['display_mr'], [2200, 2100])
        self.assertEqual(row['historical_mr_status'], 'unverified')
        self.assertEqual(row['character_rank_status'], 'missing')
        self.assertEqual(row['character_rank_evidence'], [None, None])
        self.assertTrue(row['site_available'])
        self.assertFalse(row['local_report_present'])
        self.assertFalse(row['frame_level_tracks_present'])
        self.assertNotIn('Synthetic A', json.dumps(row))
        self.assertNotIn('FAKE-A', json.dumps(row))

    def test_attached_report_tracks_have_source_clock_only(self):
        row = inventory([page()], [encode(report())])['matches'][0]
        self.assertTrue(row['local_report_present'])
        self.assertTrue(row['frame_level_tracks_present'])
        self.assertFalse(row['reports'][0]['native_frame_alignment_verified'])
        self.assertEqual(row['reports'][0]['source_timing'], 'estimated-60fps')
        self.assertEqual(row['reports'][0]['source_sample_count'], 4)

    def test_unavailable_or_partial_tracks(self):
        row = inventory([page(availability='requestable')], [encode(report(both_tracks=False))])['matches'][0]
        self.assertFalse(row['site_available'])
        self.assertTrue(row['local_report_present'])
        self.assertFalse(row['frame_level_tracks_present'])
        bad = report()
        bad['timeline']['players'][1]['inputs'] = [[None, None]]
        self.assertFalse(inventory([], [encode(bad)])['matches'][0]['frame_level_tracks_present'])

    def test_report_without_metadata_does_not_guess_ranked(self):
        row = inventory([], [encode(report())])['matches'][0]
        self.assertIsNone(row['ranked'])
        self.assertIsNone(row['site_available'])
        self.assertEqual(row['historical_mr_status'], 'missing')

    def test_conflicting_mode_metadata_does_not_guess_ranked(self):
        row = inventory([page(), page(mode=4)], [])['matches'][0]
        self.assertIsNone(row['ranked'])
        self.assertEqual(len(row['metadata']), 2)

    def test_player_match_metadata_swaps_home_side(self):
        match = {'replayId': 'SYNTHETIC', 'battleTypeId': 4, 'homeSide': 2,
                 'home': {'characterId': 10, 'mr': 1400}, 'away': {'characterId': 32, 'mr': 1800}}
        row = inventory([encode({'matches': [match]})], [])['matches'][0]
        self.assertFalse(row['ranked'])
        self.assertEqual(row['character_ids'], [32, 10])
        self.assertEqual(row['metadata'][0]['display_mr'], [1800, 1400])

    def test_conflicting_mirror_has_no_reliable_side(self):
        changed=report()
        changed['actions']['characters']={'1':32,'2':32}
        self.assertEqual(inventory([page()],[encode(changed)])['matches'][0]['character_ids'],[None,None])

    def test_character_switch_does_not_assign_set_mr_to_wrong_character(self):
        item = {'battleTypeId': 1,
                'a': {'characterId': 32, 'mr': 2200},
                'b': {'characterId': 10, 'mr': 2100},
                'games': [{'replayId': 'SYNTHETIC', 'aCharacterId': 1, 'bCharacterId': 10}]}
        row = inventory([encode(item)], [])['matches'][0]
        self.assertEqual(row['character_ids'], [1, 10])
        self.assertEqual(row['metadata'][0]['display_mr'], [None, 2100])

    def test_reversed_set_does_not_swap_actual_player_slots(self):
        changed = report()
        changed['actions']['characters'] = {'1': 10, '2': 32}
        row = inventory([page()], [encode(changed)])['matches'][0]
        self.assertEqual(row['character_ids'], [10, 32])
        self.assertEqual(row['character_order'], 'player_1_2')
        self.assertEqual(row['metadata'][0]['order'], 'set_a_b')
        self.assertEqual(row['metadata'][0]['display_mr'], [2200, 2100])

    def test_incomplete_slots_are_never_filled_with_set_order(self):
        for ids,expected in [({}, [None,None]),({'1':10},[10,None])]:
            changed=report()
            changed['actions']['characters']=ids
            row=inventory([page()],[encode(changed)])['matches'][0]
            self.assertEqual(row['character_ids'],expected)

    def test_report_character_conflict_is_visible(self):
        changed = report()
        changed['actions']['characters']['1'] = 1
        row = inventory([page()], [encode(changed)])['matches'][0]
        self.assertEqual(row['character_ids'], [None, 10])
        self.assertEqual(row['metadata'][0]['character_ids'], [32, 10])
        self.assertEqual(row['reports'][0]['character_ids'], [1, 10])

    def test_cli_stdout(self):
        cli = Path(__file__).resolve().parents[1] / 'tools' / 'ranked_inventory.py'
        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp) / 'page.html'
            saved.write_bytes(page())
            run = subprocess.run([sys.executable, str(cli), '--page', str(saved)],
                                 capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(run.stdout)['matches'][0]['replay_id'], 'SYNTHETIC')
            self.assertEqual(list(Path(tmp).iterdir()), [saved])


if __name__ == '__main__':
    unittest.main()
