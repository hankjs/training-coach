"""Offline, synthetic replay/rank fixtures for the dedicated SQLite index."""
import json
from pathlib import Path
import tempfile
import unittest

from tools.ranked_store import RankedStore
from tools.ranked_inventory import source_id


URL = 'https://sfstats.app/best-matches'


def player(uid, character, rank=None):
    row = {'fighterId': uid, 'characterId': character, 'mr': 2400}
    if rank:
        row['accolades'] = [{'kind': 'ladder-character', 'characterId': character,
                            'rank': rank, 'observedAt': '2026-12-22T00:00:00Z'}]
    return row


def match(replay='SYNTHETIC', p1=None, p2=None, *, mode=1, rounds=2):
    p1 = p1 or player('1000000001', 32, 1)
    p2 = p2 or player('1000000002', 10, 2)
    return {'battleTypeId': mode, 'a': p1, 'b': p2,
            'games': [{'replayId': replay, 'aCharacterId': p1['characterId'],
                       'bCharacterId': p2['characterId'], 'rounds': rounds,
                       'playedAt': '2026-12-21T00:00:00Z', 'availability': 'available'}]}


def report(replay='SYNTHETIC', characters=(32, 10)):
    return {'kind': 'sfstats-replay-review', 'schemaVersion': 1, 'replayId': replay,
            'timing': 'estimated-60fps', 'truncated': False, 'sampleCount': 20,
            'actions': {'semantics': 'observed-action-ids', 'events': [],
                        'characters': {str(i): c for i, c in enumerate(characters, 1)}},
            'inputs': {'semantics': 'observed-input-transitions', 'events': []},
            'timeline': {'version': 1, 'truncated': False,
                         'available': {'simFrames': True, 'inputs': True},
                         'rounds': [{'round': 0, 'startFrame': 1, 'endFrame': 10},
                                    {'round': 1, 'startFrame': 21, 'endFrame': 30}],
                         'players': [{'player': i, 'actions': [[1, 1, 20], [21, 2, 12]],
                                      'inputs': [[1, 0], [21, 16]]} for i in (1, 2)]}}


class RankedStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db_path = self.root / 'ranked.sqlite'
        self.store = RankedStore(self.db_path)
        self.addCleanup(self.store.close)

    def save(self, value, name):
        path = self.root / name
        path.write_text(json.dumps(value))
        return path

    def page(self, value, name='page.json', url=URL):
        return self.store.ingest_page(self.save(value, name), url)

    def raw(self, value, name='report.json'):
        path = self.save(value, name)
        result = self.store.ingest_report(path, 'https://sfstats.app/replays/SYNTHETIC')
        return path, result

    def test_reopen_idempotent_shared_report_and_source_hash(self):
        candidate = self.page(match())
        self.assertEqual(candidate['replay_ids'], ['SYNTHETIC'])
        self.assertEqual(self.store.reuse('SYNTHETIC')['status'], 'candidate_only')
        original, stored = self.raw(report())
        self.assertEqual(stored['source_sha256'], source_id(original.read_bytes()))
        self.assertTrue(stored['source_complete'])
        self.assertFalse(stored['native_frame_alignment_verified'])
        duplicate, second = self.raw(report(), 'duplicate.json')
        self.assertEqual(second['local_path'], str(original.resolve()))
        self.assertEqual(duplicate.read_bytes(), original.read_bytes())
        self.page(match())
        with RankedStore(self.db_path) as other:
            stats = other.progress([32, 10])
            self.assertTrue(other.reuse('SYNTHETIC')['can_reuse'])
            self.assertEqual(stats['unique_replays_by_status'], {'qualified_source': 1})
            self.assertEqual(stats['characters']['ingrid']['qualified_source_matches'], 1)
            self.assertEqual(stats['characters']['ken']['qualified_source_matches'], 1)
            self.assertEqual(len(stats['qualified_character_references']), 2)
            self.assertEqual(stats['unique_verified_source_replays'], 1)
            self.assertEqual(stats['unique_quota_selected_replays'], 1)
            self.assertEqual(stats['unique_verified_replays_excluded_by_quota'], 0)
            self.assertEqual({ref['assigned_fighter_id'] for ref in stats['qualified_character_references']},
                             {'1000000001', '1000000002'})
            self.assertEqual(other.db.execute('SELECT count(*) FROM reports').fetchone()[0], 1)
            self.assertEqual(other.db.execute('SELECT count(*) FROM sources').fetchone()[0], 2)

    def test_mr_is_not_rank_wrong_fighter_or_character_not_credited(self):
        self.page(match(p1=player('1000000001', 32), p2=player('1000000002', 10)))
        self.raw(report())
        wrong = {'fighterId': '1000000003', 'ladderPositions': {'characters': [{'characterId': 32, 'rank': 1}]}}
        wrong_char = {'fighterId': '1000000002', 'ladderPositions': {'characters': [{'characterId': 32, 'rank': 1}]}}
        self.store.ingest_ranking(self.save([wrong, wrong_char], 'ranks.json'), URL)
        stats = self.store.progress([32, 10])
        self.assertEqual(stats['unique_replays_by_status'], {'missing_top50_rank': 1})
        self.assertEqual(stats['characters']['ingrid']['qualified_source_matches'], 0)
        self.assertEqual(stats['characters']['ken']['requirements_pending']['rank_evidence'], 1)

    def test_rank_source_url_and_hash_required(self):
        self.page(match(), url=None)
        self.raw(report())
        stats = self.store.progress([32])
        self.assertEqual(stats['characters']['ingrid']['qualified_source_matches'], 0)
        self.page(match())
        self.assertEqual(self.store.progress([32])['characters']['ingrid']['qualified_source_matches'], 1)
        (self.root / 'page.json').write_text('{}')
        stats = self.store.progress([32])
        self.assertEqual(stats['unique_replays_by_status'], {'missing_or_conflicting_mode': 1})

    def test_nested_and_unordered_intervals_never_create_false_gaps(self):
        nested = report()
        nested['timeline']['players'][0]['actions'] = [[1, 1, 30], [21, 2, 1]]
        _, status = self.raw(nested)
        self.assertEqual(status['action_discontinuities'], [
            {'side': 1, 'kind': 'overlap', 'first': 21, 'last': 21, 'round_indices': [1]}])
        reverse = report('BACKWARDS')
        reverse['timeline']['players'][0]['actions'].reverse()
        _, status = self.raw(reverse, 'reverse.json')
        self.assertEqual(status['action_discontinuities'], [])
        self.assertIn('player_1_action_track_out_of_order', status['missing'])
        self.assertFalse(status['source_complete'])

    def test_count_only_selected_cohort_and_require_actual_rounds(self):
        battle = {'replayId':'SYNTHETIC','set':None,'battle':{'battleTypeId':1, 'players':[
            {'href':'/players/name-1000000001','characterId':32},
            {'href':'/players/another-1000000002','characterId':10}]}}
        slots = {'replayId':'SYNTHETIC','capture':{'status':'ready'}, 'players':[
            {'side':1,'characterId':32,'rounds':[6,1]},
            {'side':2,'characterId':10,'rounds':[0,0]}]}
        self.page([dict(battle, battle=dict(battle['battle'], replayId='DIFFERENT')),
                   dict(slots, capture=dict(slots['capture'], replayId='DIFFERENT'))], 'nested.json')
        self.assertFalse(self.store.db.execute(
            'SELECT 1 FROM metadata WHERE replay_id=? AND (json_extract(row_json, "$.round_count") '
            'IS NOT NULL OR json_extract(row_json, "$.battle_type_id") IS NOT NULL)', ('SYNTHETIC',)).fetchone())
        self.page([battle, player('1000000001',32,1)])
        self.raw(report())
        self.assertFalse(self.store.progress([32])['qualified_character_references'])
        self.page(slots, 'slots.json')
        self.assertEqual(self.store.progress([32])['unique_replays_by_status']['qualified_source'], 1)
        self.assertEqual(self.store.progress([10])['unique_replays_by_status']['only_unselected_character_qualified'], 1)
        self.assertFalse(self.store.progress([10])['qualified_character_references'])

    def test_partial_then_complete_then_tamper_then_recover(self):
        self.page(match())
        partial = report()
        partial['timeline']['players'][0]['actions'][1][0] += 1
        path, status = self.raw(partial, 'partial.json')
        self.assertEqual(status['status'], 'partial_source')
        self.assertTrue(status['can_reuse'])
        self.assertTrue(status['needs_complete_report'])
        self.assertIn('player_1_action_track_gap', status['missing'])
        self.assertEqual(status['action_discontinuities'], [
            {'side': 1, 'kind': 'gap', 'first': 21, 'last': 21, 'round_indices': [1]}])
        self.assertEqual(self.store.progress([32])['characters']['ingrid']['qualified_source_matches'], 0)
        complete, status = self.raw(report(), 'complete.json')
        self.assertEqual(status['local_path'], str(complete.resolve()))
        self.assertFalse(status['needs_complete_report'])
        self.assertEqual(self.store.ingest_report(path)['local_path'], str(complete.resolve()))
        complete.write_text('{}')
        self.assertFalse(self.store.reuse('SYNTHETIC')['can_reuse'])
        self.assertEqual(self.store.reuse('SYNTHETIC')['status'], 'missing_or_changed_source')
        self.assertEqual(self.store.progress([32])['characters']['ingrid']['qualified_source_matches'], 0)
        fresh, status = self.raw(report(), 'fresh.json')
        self.assertTrue(status['can_reuse'])
        self.assertEqual(status['local_path'], str(fresh.resolve()))

    def test_mirror_once_with_both_eligible_players(self):
        first = player('1000000001', 32, 1)
        second = player('1000000002', 32, 2)
        self.page([match('FIRST', first, second), match('SECOND', second, first)])
        self.raw(report('FIRST', (32, 32)), 'one.json')
        self.raw(report('SECOND', (32, 32)), 'two.json')
        stats = self.store.progress(['ingrid'])
        row = stats['characters']['ingrid']
        self.assertEqual(row['qualified_source_matches'], 2)
        self.assertEqual(row['distinct_sampled_players'], 2)
        self.assertEqual(row['max_player_share'], .5)
        self.assertEqual(row['matches_remaining'], 498)
        self.assertEqual(row['verified_source_matches'], 2)
        self.assertEqual(row['verified_player_matches'], {'1000000001': 2, '1000000002': 2})
        self.assertEqual(row['native_verified_matches'], 0)
        self.assertEqual(len(stats['qualified_character_references']), 2)
        self.assertEqual(stats['qualified_character_references'][0]['eligible_fighter_ids'],
                         ['1000000001', '1000000002'])

    def test_player_cap_keeps_all_originals_and_does_not_fill_other_player_shortfall(self):
        first = player('1000000001', 32, 1)
        second = player('1000000003', 32, 2)
        opponent = player('1000000002', 10, 1)
        replays = [f'GAME{i:05d}' for i in range(12)]
        self.page([match(replay, first, opponent) for replay in replays])
        self.store.ingest_ranking(self.save(second, 'zero-player.json'), URL)
        originals = [self.raw(report(replay), f'{replay}.json')[0] for replay in replays]
        stats = self.store.progress(['ingrid', 'ken'])
        row = stats['characters']['ingrid']
        self.assertEqual(row['verified_source_matches'], 12)
        self.assertEqual(row['verified_player_matches'], {'1000000001': 12})
        self.assertEqual(row['quota_fighter_ids'], ['1000000001', '1000000003'])
        self.assertEqual(row['qualified_source_matches'], 10)
        self.assertEqual(row['over_quota_source_matches'], 2)
        self.assertEqual(row['assigned_player_matches'], {'1000000001': 10})
        self.assertEqual(row['matches_remaining'], 490)
        self.assertEqual(row['players_remaining'], 49)
        self.assertFalse(row['quota_met'])
        self.assertEqual(stats['quota_player_limit'], 50)
        self.assertEqual(stats['quota_matches_per_player'], 10)
        self.assertEqual(stats['target_matches_per_character'], 500)
        self.assertEqual(stats['unique_replays_by_status'], {'qualified_source': 12})
        self.assertEqual(stats['unique_verified_source_replays'], 12)
        self.assertEqual(stats['unique_quota_selected_replays'], 10)
        self.assertEqual(stats['unique_verified_replays_excluded_by_quota'], 2)
        self.assertEqual(len(stats['qualified_character_references']), 20)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM reports').fetchone()[0], 12)
        self.assertTrue(all(path.is_file() for path in originals))
        self.assertTrue(all(self.store.reuse(replay)['can_reuse'] for replay in replays))
        self.assertEqual(self.store.progress(['ken', 'ingrid']), stats)

    def test_mirror_augmenting_paths_fill_each_players_ten_slots(self):
        players = [player(f'100000000{i}', 32, i) for i in (1, 2, 3)]
        opponent = player('1000000009', 10)
        matches, reports = [], []
        for i, fighter in enumerate(players):
            for j in range(9):
                replay = f'FIX{i}{j}'
                matches.append(match(replay, fighter, opponent))
                reports.append(report(replay))
        for replay, a, b in (('MIR1', players[0], players[1]), ('MIR2', players[1], players[2]),
                             ('MIR3', players[0], players[1])):
            matches.append(match(replay, a, b))
            reports.append(report(replay, (32, 32)))
        self.page(matches)
        for raw in reports:
            self.raw(raw, raw['replayId'] + '.json')
        stats = self.store.progress([32])
        row = stats['characters']['ingrid']
        self.assertEqual(row['qualified_source_matches'], 30)
        self.assertEqual(row['verified_source_matches'], 30)
        self.assertEqual(row['over_quota_source_matches'], 0)
        self.assertEqual(row['assigned_player_matches'], {p['fighterId']: 10 for p in players})
        self.assertEqual(row['verified_player_matches'], {'1000000001': 11, '1000000002': 12, '1000000003': 10})
        refs = {ref['replay_id']: ref for ref in stats['qualified_character_references']}
        self.assertEqual(refs['MIR2']['assigned_fighter_id'], '1000000003')
        self.assertEqual(refs['MIR2']['participant_source_sides'], {'1000000002': None, '1000000003': None})
        self.assertEqual(stats['unique_quota_selected_replays'], 30)

    def test_repeated_historical_rank_positions_do_not_exceed_fifty_accounts(self):
        active = [player(f'{1000000100 + i}', 32, 2) for i in range(51)]
        zero = player('1000000001', 32, 1)
        opponent = player('1000000002', 10)
        matches = [match(f'GAME{i:05d}', fighter, opponent) for i, fighter in enumerate(active)]
        self.page(matches)
        self.store.ingest_ranking(self.save([zero, player(active[0]['fighterId'], 32, 1)], 'ranking.json'), URL)
        for i in range(51):
            replay = f'GAME{i:05d}'
            self.raw(report(replay), f'{replay}.json')
        stats = self.store.progress([32])
        row = stats['characters']['ingrid']
        self.assertEqual(row['top50_source_players'], 52)
        self.assertEqual(row['verified_source_matches'], 51)
        self.assertEqual(row['qualified_source_matches'], 50)
        self.assertEqual(row['over_quota_source_matches'], 1)
        self.assertEqual(row['quota_fighter_ids'], [p['fighterId'] for p in active[:50]])
        self.assertNotIn(zero['fighterId'], row['quota_fighter_ids'])
        self.assertEqual(row['distinct_sampled_players'], 50)
        self.assertFalse(row['quota_met'])
        self.assertEqual(row['matches_remaining'], 450)
        self.assertEqual(stats['unique_verified_replays_excluded_by_quota'], 1)

    def test_independent_pending_reasons_and_raw_unranked_candidates(self):
        value = [match(p1=player('1000000001', 32)), {'replayId': 'UNKNOWN'}]
        self.page(value)
        stats = self.store.progress([32])
        self.assertEqual(stats['unique_replays_by_status'], {'missing_or_changed_report': 1,
                                                            'missing_or_conflicting_mode': 1})
        self.assertEqual(stats['characters']['ingrid']['requirements_pending'], {'report': 1, 'rank_evidence': 1})
        self.assertEqual(self.store.reuse('UNKNOWN')['status'], 'candidate_only')

    def test_conflicting_modes_or_player_pairs_do_not_count(self):
        self.page(match())
        self.raw(report())
        self.page(match(mode=4), 'conflict.json')
        self.assertEqual(self.store.progress([32])['unique_replays_by_status'], {'missing_or_conflicting_mode': 1})
        self.page(match('OTHER'), 'other.json')
        self.page(match('OTHER', p1=player('1000000003', 32, 3)), 'other-conflict.json')
        self.raw(report('OTHER'), 'other-report.json')
        self.assertEqual(self.store.progress([32])['unique_replays_by_status']['missing_or_conflicting_player_identity'], 1)

    def test_set_unordered_but_explicit_side_and_round_count_checked(self):
        self.page(match())
        self.raw(report(characters=(10, 32)))
        self.assertEqual(self.store.progress([32])['characters']['ingrid']['qualified_source_matches'], 1)
        ordered = {'replayId': 'SYNTHETIC', 'battleTypeId': 1, 'homeSide': 1,
                   'home': player('1000000001', 32), 'away': player('1000000002', 10), 'rounds': 2}
        self.page(ordered, 'ordered.json')
        self.assertEqual(self.store.progress([32])['unique_replays_by_status'], {'report_character_conflict': 1})
        self.page(match('OTHER', rounds=3), 'other.json')
        self.raw(report('OTHER'), 'other-report.json')
        self.assertEqual(self.store.progress([32])['unique_replays_by_status']['incomplete_report_or_round_count'], 1)

    def test_partial_order_and_distinct_fighter_identity_are_required(self):
        self.page(match())
        self.raw(report(characters=(10, 32)))
        partial = {'replayId': 'SYNTHETIC', 'battleTypeId': 1, 'homeSide': 1,
                   'home': player('1000000001', 32), 'away': {'characterId': 10}, 'rounds': 2}
        self.page(partial, 'partial.json')
        self.assertEqual(self.store.progress(['32'])['unique_replays_by_status'], {'report_character_conflict': 1})
        partial['away']['characterId'] = 32
        self.page(partial, 'contradictory.json')
        self.assertEqual(self.store.progress([32])['unique_replays_by_status'],
                         {'missing_or_conflicting_player_identity': 1})
        self.page(match('SELF', p2=player('1000000001', 10, 2)), 'self.json')
        self.raw(report('SELF'), 'self-report.json')
        self.assertEqual(self.store.progress([32])['unique_replays_by_status'],
                         {'missing_or_conflicting_player_identity': 2})

    def test_conflicting_complete_reports_withheld_in_either_order(self):
        self.page([match('FIRST'), match('SECOND')])
        self.raw(report('FIRST'), 'first-correct.json')
        self.raw(report('SECOND', (10, 32)), 'second-conflicting.json')
        _, first = self.raw(report('FIRST', (10, 32)), 'first-conflicting.json')
        _, second = self.raw(report('SECOND'), 'second-correct.json')
        for row in (first, second):
            self.assertTrue(row['can_reuse'])
            self.assertTrue(row['needs_review'])
            self.assertEqual(row['status'], 'conflicting_reports')
            self.assertEqual(len(row['conflicting_source_hashes']), 1)
        self.assertEqual(self.store.progress([32])['unique_replays_by_status'], {'conflicting_reports': 2})

    def test_zero_sample_count_and_input_after_action_track_incomplete(self):
        self.page(match())
        raw = report()
        raw['sampleCount'] = 0
        raw['timeline']['players'][0]['inputs'] = [[1, 0], [999999, 99]]
        _, stored = self.raw(raw)
        self.assertIn('missing_or_invalid_sample_count', stored['missing'])
        self.assertIn('player_1_input_track_gap', stored['missing'])
        self.assertFalse(stored['source_complete'])

    def test_legacy_report_index_revalidated_from_original_source(self):
        self.page(match())
        raw = report()
        raw['sampleCount'] = 0
        self.raw(raw)
        with self.store.db:
            legacy = json.loads(self.store.db.execute('SELECT row_json FROM reports').fetchone()[0])
            legacy.pop('source_track_sha256')
            legacy['source_complete'] = True
            self.store.db.execute('UPDATE reports SET row_json=?', (json.dumps(legacy),))
        with RankedStore(self.db_path) as reopened:
            self.assertFalse(reopened.reuse('SYNTHETIC')['source_complete'])
            self.assertEqual(reopened.progress([32])['characters']['ingrid']['qualified_source_matches'], 0)

    def test_robkof_world_rank_ignores_missing_cfn_row_and_accepts_ties(self):
        def row(rank, fighter_slug, char='Ingrid'):
            return (f'<tr><td class="sf6-rank"><span>{rank}</span></td>'
                    f'<td class="sf6-player"><a href="https://robkof.com/en/sf6/player/{fighter_slug}/">player</a></td>'
                    f'<td class="sf6-fighter"><span>{char}</span></td></tr>')
        html = ('<link rel="canonical" href="https://robkof.com/en/sf6-ranking/">'
                '<h1 class="sf6-title">SF6 World Ranking · Ingrid</h1><table>'
                + row(1, 'unknown-account') + row(2, 'conta-1000000001')
                + row(2, 'conta-1000000003') + row(4, 'conta-1000000004', 'Ken') + '</table>')
        path = self.root / 'ranking.html'
        path.write_text(html)
        self.assertEqual(self.store.ingest_ranking(path)['rank_evidence_rows'], 2)
        self.page(match(p1=player('1000000001', 32), p2=player('1000000002', 10)))
        self.raw(report())
        stats = self.store.progress([32, 10])
        self.assertEqual(stats['characters']['ingrid']['qualified_source_matches'], 1)
        self.assertEqual(stats['characters']['ken']['qualified_source_matches'], 0)
        self.assertEqual(stats['characters']['ingrid']['top50_source_players'], 2)
        path.unlink()
        self.assertEqual(self.store.progress([32])['characters']['ingrid']['qualified_source_matches'], 0)

        outdated = self.root / 'outdated.html'
        outdated.write_text(html + '<p class="sf6-alert">Showing the list, marked as outdated.</p>')
        self.store.ingest_ranking(outdated)
        row = self.store.progress([32])['characters']['ingrid']
        self.assertEqual(row['qualified_source_matches'], 0)
        self.assertEqual(row['outdated_top50_source_players'], 2)


if __name__ == '__main__':
    unittest.main()
