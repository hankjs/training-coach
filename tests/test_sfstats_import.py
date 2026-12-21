"""Synthetic contract tests; no third-party match data or game API is needed."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from import_sfstats import ImportFailure, import_bytes, summary


def fixture():
    report = {'schemaVersion': 1, 'kind': 'sfstats-replay-review', 'replayId': 'SYNTHETIC',
              'timing': 'estimated-60fps', 'truncated': False, 'omittedEvents': 0,
              'actions': {'semantics': 'observed-action-ids', 'tableVersion': 2,
                          'characters': {'1': 1, '2': 32}, 'controls': {'1': 'classic', '2': 'modern'},
                          'omittedEvents': 0,
                          'events': [{'round': 0, 'frame': 3, 'player': 1, 'actionId': 906,
                                      'label': '236PP', 'labelConfidence': 'high', 'confidence': 'high'},
                                     {'round': 0, 'frame': 3, 'player': 2, 'actionId': 906,
                                      'label': '236HP', 'labelConfidence': None, 'confidence': 'medium'}]},
              'inputs': {'semantics': 'observed-input-transitions', 'omittedEvents': 0,
                         'events': [{'round': 0, 'frame': 3, 'player': 1, 'kind': 'HP'}],
                         'unreliableChordPlayers': [1]},
              'timeline': {'version': 1, 'fps': 60, 'frameOffsetSeconds': -6.2,
                           'truncated': False, 'rounds': [{'round': 0, 'startFrame': 440, 'endFrame': 900}],
                           'players': [{'player': 1, 'inputs': [[440, 4], [443, 36]],
                                        'actions': [[443, 906, 9]], 'x': [[440, -150]],
                                        'drive': [[440, 60000]]}, {'player': 2}]}}
    return {'replayId': 'SYNTHETIC', 'id': 'example-job',
            'analysis': {'status': 'ready', 'parserVersion': 2, 'report': report},
            'scenarios': {'schemaVersion': 1, 'kind': 'sfstats-scenarios', 'replayId': 'SYNTHETIC',
                          'records': [{'round': 0, 'frame': 10, 'distance': 146,
                                       'context': {'drive': [5.2, 5.6]},
                                       'attackerOption': {'option': 'strike', 'move': 906},
                                       'outcome': {'outcome': 'attackerThrow', 'frame': 40}}]}}


def ingest(value):
    return import_bytes(json.dumps(value).encode(), source_url='https://sfstats.app/replays/SYNTHETIC',
                        received_utc='2026-12-21T00:00:00+00:00')


class ImportContract(unittest.TestCase):
    def test_does_not_promote_source_labels_or_guess_game_build(self):
        result = ingest(fixture())
        self.assertEqual(result['evidence']['tier'], 'observed')
        self.assertFalse(result['evidence']['auto_execution_allowed'])
        self.assertFalse(result['evidence']['local_action_mapping_verified'])
        self.assertIsNone(result['identity']['game_build'])
        self.assertEqual(result['source']['action_table_version'], 2)
        self.assertEqual(result['observations']['actions']['source']['events'][0]['labelConfidence'], 'high')

    def test_keeps_same_action_ids_scoped_to_characters_and_controls(self):
        result = ingest(fixture())
        self.assertEqual(result['identity']['players'][0]['source_character_id'], 1)
        self.assertEqual(result['identity']['players'][1]['source_character_id'], 32)
        events = result['observations']['actions']['source']['events']
        self.assertEqual([event['actionId'] for event in events], [906, 906])
        self.assertEqual([event['label'] for event in events], ['236PP', '236HP'])
        self.assertEqual(result['identity']['players'][1]['source_controls'], 'modern')

    def test_source_clocks_remain_separate_without_frame_arithmetic(self):
        result = ingest(fixture())
        self.assertEqual(result['observations']['actions']['source']['events'][0]['frame'], 3)
        self.assertEqual(result['observations']['timeline']['source']['players'][0]['inputs'][1][0], 443)
        self.assertNotEqual(result['clocks']['report_events']['domain'], result['clocks']['timeline']['domain'])
        self.assertTrue(all(clock['conversion_to_native_frame'] is None for clock in result['clocks'].values()))

    def test_masks_holds_and_resource_units_are_not_inferred(self):
        result = ingest(fixture())
        timeline = result['observations']['timeline']
        self.assertEqual(timeline['source']['players'][0]['inputs'], [[440, 4], [443, 36]])
        self.assertIsNone(timeline['input_mask_encoding'])
        self.assertIsNone(timeline['input_stream_complete'])
        self.assertEqual(timeline['source']['players'][0]['drive'][0][1], 60000)
        self.assertEqual(result['observations']['scenarios']['source']['records'][0]['context']['drive'], [5.2, 5.6])
        self.assertIn('unverified', timeline['units']['drive'])

    def test_later_scenario_outcome_is_not_rewritten_as_first_strike_success(self):
        result = ingest(fixture())
        scenario = result['observations']['scenarios']['source']['records'][0]
        self.assertEqual(scenario['attackerOption']['option'], 'strike')
        self.assertEqual(scenario['outcome']['outcome'], 'attackerThrow')
        self.assertFalse(result['evidence']['counter_options_verified'])

    def test_missing_optional_tracks_stay_unknown(self):
        result = ingest({'kind': 'sfstats-replay-review', 'schemaVersion': 1, 'replayId': 'EMPTY'})
        self.assertIsNone(result['source']['truncated'])
        self.assertIsNone(result['source']['omitted_events']['report'])
        self.assertIsNone(result['observations']['actions']['source'])
        self.assertIsNone(result['observations']['timeline']['source'])
        self.assertEqual(summary(result)['action_events'], 0)
        self.assertFalse(summary(result)['auto_execution_allowed'])

    def test_source_quality_warnings_survive(self):
        job = fixture()
        job['analysis']['report']['actions']['omittedEvents'] = 3
        job['analysis']['report']['truncated'] = True
        result = ingest(job)
        self.assertEqual(result['source']['omitted_events']['actions'], 3)
        self.assertEqual(result['observations']['input_transitions']['source']['unreliableChordPlayers'], [1])
        reasons = ' '.join(result['evidence']['limitations'])
        self.assertIn('unreliable', reasons)
        self.assertIn('omitted', reasons)
        self.assertIn('truncation', reasons)

    def test_future_schema_and_wrong_semantics_fail_visibly(self):
        for path, value in [('schemaVersion', 2), ('timeline.version', 2), ('inputs.semantics', 'complete-exact-inputs')]:
            job = fixture()
            report = job['analysis']['report']
            keys = path.split('.')
            target = report if len(keys) == 1 else report[keys[0]]
            target[keys[-1]] = value
            with self.subTest(path=path), self.assertRaises(ImportFailure):
                ingest(job)

    def test_duplicate_players_and_mismatched_replay_ids_fail(self):
        job = fixture()
        job['analysis']['report']['timeline']['players'].append({'player': 1})
        with self.assertRaises(ImportFailure):
            ingest(job)
        job = fixture()
        job['scenarios']['replayId'] = 'OTHER'
        with self.assertRaises(ImportFailure):
            ingest(job)

    def test_multiple_reports_are_not_silently_combined(self):
        job = fixture()
        other = copy.deepcopy(job)
        other['analysis']['report']['replayId'] = 'OTHER'
        with self.assertRaises(ImportFailure):
            ingest([job, other])

    def test_html_flight_chunks_are_parsed_as_data_not_executed(self):
        row = 'a:' + json.dumps(['$', '$L1', None, {'initialJob': fixture()}]) + '\n'
        cut = len(row) // 2
        html = '<script>throw new Error("never execute");</script>'
        for part in (row[:cut], row[cut:]):
            html += '<script>self.__next_f.push(' + json.dumps([1, part]) + ')</script>'
        result = import_bytes(html.encode())
        self.assertEqual(summary(result)['action_events'], 2)
        self.assertEqual(result['source']['job_id'], 'example-job')
        self.assertEqual(result['source']['parser_version'], 2)

    def test_unknown_page_and_nonpublic_provenance_are_rejected(self):
        with self.assertRaises(ImportFailure):
            import_bytes(b'<html>no report</html>')
        for url in ('http://sfstats.app/replays/X', 'https://example.com/X', 'https://sfstats.app/X?token=secret'):
            with self.subTest(url=url), self.assertRaises(ImportFailure):
                import_bytes(json.dumps(fixture()).encode(), source_url=url)


if __name__ == '__main__':
    unittest.main()
