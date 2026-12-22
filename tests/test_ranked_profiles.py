"""Offline profile linkage and deliberately misleading leaderboard fixtures."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.ranked_fetch import DB_NAME
from tools.ranked_profiles import SITE, find_targets, ingest_profiles, pending_urls, profile_id
from tools.ranked_store import RankedStore
from tests.test_ranked_store import match, player, report


A = '1000000001'
B = '1000000002'
FIRST = '/players/first-' + A
SECOND = '/players/second-' + B


def html(canonical, data, anchors=()):
    return ('<link rel="canonical" href="' + canonical + '">' +
            ''.join('<a href="' + a + '">public</a>' for a in anchors) +
            '<script>' + json.dumps(data) + '</script>')


class RankedProfileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.profiles = self.root / 'profiles'
        self.profiles.mkdir()
        self.store = RankedStore(self.root / DB_NAME)
        self.addCleanup(self.store.close)

    def replay(self, replay='SYNTHETIC', ids=(32, 10), hrefs=(FIRST, SECOND),
               anchors=None, names=('First', 'Second'), mode=1, partial=False,
               canonical=None, swaps=False, rank=None, group=None):
        url = SITE + '/replays/first-vs-second-' + replay
        players = [{'name': n, 'href': h, 'characterId': c} for n, h, c in zip(names, hrefs, ids)]
        data = [match(replay, player(A, ids[0], rank), player(B, ids[1]), mode=mode),
                {'replayId': replay, 'battle': {'battleTypeId': mode, 'players': players}, 'set': group},
                report(replay, ids)]
        if partial:
            data[2]['truncated'] = True
        if swaps:
            players.reverse()
        path = self.root / (replay + '.html')
        path.write_text(html(canonical or url, data, hrefs if anchors is None else anchors))
        self.store.ingest_page(path, url)
        self.store.ingest_report(path, url)
        return path

    def profile(self, uid=A, href=FIRST, name='First', rows=None, canonical=None, extra=None, **fields):
        main = {'baseHref': href, 'fighterId': uid, 'initialIdentity': {'name': name},
                'ladderPositions': {'overall': 1, 'characters': rows or []}}
        main.update(fields)
        path = self.profiles / (uid + '.html')
        path.write_text(html(canonical or SITE + href, [main, extra]))
        return path

    def run_cli(self, *args):
        result = subprocess.run([sys.executable, '-B', '-m', 'tools.ranked_profiles', str(self.root), *args],
                                text=True, capture_output=True, check=True)
        self.assertEqual(result.stderr, '')
        return result.stdout

    def test_cli_exact_urls_no_writes_dedup_and_existing_file(self):
        self.replay()
        self.replay('REPLAY002')
        before = (self.root / DB_NAME).read_bytes()
        self.assertEqual(self.run_cli(), SITE + FIRST + '\n' + SITE + SECOND + '\n')
        self.assertEqual(self.run_cli('--limit', '1'), SITE + FIRST + '\n')
        self.assertEqual(self.run_cli('--limit', '0'), '')
        self.profile()
        self.assertEqual(self.run_cli(), SITE + SECOND + '\n')
        self.assertEqual((self.root / DB_NAME).read_bytes(), before)
        self.assertFalse((self.root / 'refresh.lock').exists())

    def test_replay_requires_complete_ranked_unchanged_source_and_matching_canonical(self):
        self.replay('REPLAY001', mode=2)
        self.replay('REPLAY002', partial=True)
        self.replay('REPLAY003', canonical=SITE + '/replays/bad-REPLAY002')
        self.replay('REPLAY004').write_text('changed')
        self.assertEqual(pending_urls(self.root), [])

    def test_only_matching_participants_not_other_links(self):
        self.replay('REPLAY001', hrefs=(FIRST[:-1] + '5', SECOND))
        self.assertEqual(pending_urls(self.root), [])
        self.replay('REPLAY003', anchors=(SECOND, '/players/unrelated-' + A))
        self.assertEqual(pending_urls(self.root), [SITE + SECOND])

    def test_reversed_unordered_battle_and_mirror_do_not_swap_or_duplicate_ranks(self):
        self.replay('REPLAY001', swaps=True)
        self.replay('REPLAY002', swaps=True, ids=(32, 32))
        self.assertEqual(pending_urls(self.root), [SITE + FIRST, SITE + SECOND])
        self.profile(rows=[{'rank': 3, 'characterId': 32}])
        ingest_profiles(self.root)
        self.assertEqual(pending_urls(self.root), [SITE + SECOND])
        target, = find_targets(self.root)
        self.assertEqual(target.games, {32: {'REPLAY002'}, 10: {'REPLAY001'}})
        self.assertFalse(target.primary)

    def test_battle_with_set_must_correspond_to_anchor_game_and_players(self):
        def group(replay):
            return match(replay, player(A, 32), player(B, 10))

        self.replay('REPLAY001', group=group('ANOTHER01'))
        wrong = group('REPLAY002')
        wrong['a']['profileHref'] = SECOND
        self.replay('REPLAY002', group=wrong)
        self.assertEqual(pending_urls(self.root), [])
        alias = group('REPLAY003')
        alias['b'].update(name='Tournament alias', profileHref=SECOND)
        self.replay('REPLAY003', group=alias, swaps=True)
        self.assertEqual(pending_urls(self.root), [SITE + FIRST, SITE + SECOND])

    def test_prioritize_missing_games_then_other_purchased_side(self):
        self.replay('REPLAY001', ids=(32, 10), rank=1)
        self.assertEqual(pending_urls(self.root), [SITE + SECOND])
        self.replay('REPLAY002', ids=(33, 10), rank=1)
        self.replay('REPLAY003', ids=(22, 33))
        b, a = find_targets(self.root)
        self.assertEqual(b.primary, {'REPLAY002'})
        self.assertEqual(a.primary, {'REPLAY003'})
        self.assertEqual(a.games, {22: {'REPLAY003'}})

    def test_changed_page_under_short_index_lock_cannot_be_imported(self):
        self.replay()
        page = self.profile(rows=[{'rank': 3, 'characterId': 32}])
        from tools.ranked_fetch import index_lock

        def replacement(root):
            page.write_text('replacement')
            return index_lock(root)

        with patch('tools.ranked_profiles.index_lock', side_effect=replacement):
            summary = ingest_profiles(self.root)
        self.assertEqual(summary['counts']['rejected'], 1)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM rankings').fetchone()[0], 0)

    def test_invalid_hrefs_and_valid_encoded_name(self):
        for bad in ('/players/x%2Fy-', '/players/x%3Fy-', '/players/x%252f-', '/players/x%00-',
                    '/players/x%5cy-', '/players/x%ff-', '/players/-', '/players/x#-', '//evil/players/x-'):
            self.assertIsNone(profile_id(bad + A))
        self.assertEqual(profile_id('/players/%E3%81%93%E3%81%AA76-' + A), A)

    def test_unpurchased_not_targeted_and_name_conflicts_block_only_one_id(self):
        self.replay('REPLAY001', ids=(32, 33))
        self.assertEqual(pending_urls(self.root), [SITE + FIRST])
        self.replay('REPLAY002', names=('Changed', 'Second'))
        self.assertEqual(pending_urls(self.root), [SITE + SECOND])

    def test_profile_main_identity_and_character_evidence_are_mandatory(self):
        self.replay()
        for kwargs in ({'fighterId': B}, {'canonical': SITE + SECOND}, {'name': 'Second'},
                       {'baseHref': SECOND}, {'ladderPositions': None},
                       {'extra': {'baseHref': SECOND, 'ladderPositions': {}}}):
            self.profile(rows=[{'rank': 2, 'characterId': 32}], **kwargs)
            self.assertEqual(ingest_profiles(self.root)['counts']['rejected'], 1, kwargs)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM rankings').fetchone()[0], 0)

    def test_unrelated_rankings_overall_and_other_character_never_imported(self):
        self.replay()
        self.profile(rows=[{'rank': 1, 'characterId': 10}], extra=player(B, 10, 1))
        summary = ingest_profiles(self.root)
        self.assertEqual(summary['counts']['no_matching_rank'], 1)
        self.assertEqual(summary['counts']['downloaded'], 1)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM rankings').fetchone()[0], 0)
        self.assertEqual(self.store.progress()['unique_replays_by_status'], {'missing_top50_rank': 1})

    def test_unknown_rank_time_preserved_top50_inclusive_stable_ingestion(self):
        self.replay()
        self.profile(rows=[{'rank': 50, 'characterId': 32}], extra=player(B, 10, 1))
        summary = json.loads(self.run_cli('--ingest'))
        self.assertFalse(summary['rank_at_match_verified'])
        self.assertEqual(summary['counts']['unknown_observed_at'], 1)
        self.assertIsNone(summary['profiles'][0]['rankings'][0]['observed_at'])
        self.assertEqual(summary['counts']['top50_character_rows'], 1)
        ingest_profiles(self.root)
        self.assertEqual([tuple(r) for r in self.store.db.execute(
            'SELECT fighter_id,character,rank,observed_at FROM rankings')], [(A, 'ingrid', 50, '')])
        self.assertEqual(self.store.progress()['unique_replays_by_status'], {'qualified_source': 1})

    def test_conflicting_invalid_rank_and_observation_not_accepted(self):
        self.replay()
        for values in ((1, 2), (0,), (True,), (2**63,)):
            self.profile(rows=[{'characterId': 32, 'rank': n} for n in values])
            self.assertEqual(ingest_profiles(self.root)['counts']['rejected'], 1)
        self.profile(rows=[{'characterId': 32, 'rank': 2, 'observedAt': 'not-a-date'}])
        self.assertEqual(ingest_profiles(self.root)['counts']['rejected'], 1)

    def test_same_id_multiple_target_characters_keeps_only_matching_character_ladders(self):
        self.replay()
        self.replay('REPLAY002', ids=(22, 10))
        stamp = '2026-12-22T00:00:00Z'
        self.profile(rows=[{'rank': 51, 'characterId': 32, 'observedAt': stamp},
                           {'rank': 2, 'characterId': 22}, {'rank': 1, 'characterId': 33}])
        summary = ingest_profiles(self.root)
        self.assertEqual(summary['counts']['top50_character_rows'], 1)
        self.assertEqual(self.store.progress()['unique_replays_by_status'],
                         {'qualified_source': 1, 'missing_top50_rank': 1})
        self.assertEqual(self.store.db.execute('SELECT observed_at FROM rankings WHERE rank=51').fetchone()[0],
                         stamp)


if __name__ == '__main__':
    unittest.main()
