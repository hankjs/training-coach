import json
import unittest
from contextlib import closing
from unittest.mock import patch
from pathlib import Path
import sqlite3
import tempfile
import zlib

from tools import import_sfstats
from tools.archive_io import digest, encode

from tools.ranked_sides import run, score_pair


class RankedSideTests(unittest.TestCase):
    def setUp(self):
        game = dict(replayId='R1', playedAt='2026-11-01T00:00:00Z', rounds=3, winner='a',
                    aRounds=2, bRounds=1, aCharacterId=28, bCharacterId=28)
        self.group = dict(battleTypeId=1, games=[game], a=dict(fighterId='123'), b=dict(fighterId='456'))
        self.game = game
        self.watch = dict(replayId='R1', playedAt=game['playedAt'], players=[
            dict(side=2, characterId=28, rounds=[1, 0, 6]),
            dict(side=1, characterId=28, rounds=[0, 8, 0])])
        self.page = [self.group, self.watch]

    def check(self):
        return score_pair(json.dumps(self.page).encode(), 'R1')

    def test_rounds_not_names_or_list_order(self):
        self.assertEqual(self.check()['123']['side'], 2)
        self.watch['players'].reverse()
        self.assertEqual(self.check()['456']['side'], 1)
        self.game.update(winner='b', aRounds=1, bRounds=2)
        self.assertEqual(self.check()['123']['side'], 1)

    def test_no_set_does_not_identify_a_side(self):
        self.page.pop(0)
        self.assertIsNone(self.check())

    def test_conflicting_game_metadata(self):
        for field, value in [('winner', 'b'), ('aRounds', 1), ('aCharacterId', 25),
                             ('playedAt', 'other'), ('rounds', 2), ('bRounds', True)]:
            with self.subTest(field=field):
                old = self.game[field]
                self.game[field] = value
                with self.assertRaises(ValueError):
                    self.check()
                self.game[field] = old

    def test_no_inference_with_ambiguous_scores(self):
        for left, right in [([0,0,1], [1,1,0]), ([0,0,0], [1,0,6]), ([0,1,0], [1,1,6]),
                            ([0,1,0], [1,0,99]), ([0,1,0], [1,0,True]), ([0,1], [1,0,1])]:
            with self.subTest(pair=(left, right)):
                self.watch['players'][1]['rounds'] = left
                self.watch['players'][0]['rounds'] = right
                with self.assertRaises(ValueError):
                    self.check()

    def test_duplicate_page_or_account(self):
        self.page.append(self.watch)
        with self.assertRaises(ValueError):
            self.check()
        self.page.pop()
        self.group['b'] = self.group['a']
        with self.assertRaises(ValueError):
            self.check()

    def test_explicit_fields_must_not_contradict_scores(self):
        for key, value in [('battleTypeId', 3), ('capture', {'status': 'failed'}),
                           ('capture', {'status': 'ready', 'replayId': 'R2'})]:
            self.watch[key] = value
            with self.assertRaises(ValueError):
                self.check()
            del self.watch[key]
        self.watch['players'][0]['fighterId'] = '456'
        with self.assertRaises(ValueError):
            self.check()

    def test_track_binding_and_no_side_promotion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ranked = root/'ranked'
            ranked.mkdir()
            source = ranked/'sample.json'
            source.write_text(json.dumps(self.page))
            sha = digest(source.read_bytes())
            players = [dict(side=i, source_character_id=28) for i in (1, 2)]
            track = dict(source=dict(sha256=sha), identity=dict(replay_id='R1', players=players),
                         observations=dict(timeline=dict(source=dict(rounds=[{}, {}, {}]))))
            payload = zlib.compress(encode(track).encode())
            version = digest(encode([digest(Path(import_sfstats.__file__).read_bytes()), None, 'utc']).encode())
            with sqlite3.connect(ranked/'ranked.sqlite3') as db:
                db.executescript("""
                    CREATE TABLE ranked_refs(character,replay_id,player_sides_json);
                    CREATE TABLE ranked_tracks(replay_id,source_sha,parser_sha,payload_sha,observations_zlib);
                    CREATE TABLE sources(sha256,path,url,received_utc);
                    CREATE TABLE reports(replay_id,source_sha256,row_json);
                """)
                db.execute('INSERT INTO ranked_refs VALUES (?,?,?)', ('mai','R1',json.dumps({'123': 2})))
                db.execute('INSERT INTO ranked_tracks VALUES (?,?,?,?,?)', ('R1',sha,version,digest(payload),payload))
                db.execute('INSERT INTO sources VALUES (?,?,?,?)', (sha,str(source),None,'utc'))
                db.execute('INSERT INTO reports VALUES (?,?,?)', ('R1',sha,json.dumps({'source_complete': True})))
                db.commit()
                self.assertEqual(run(root)['counts']['known_agreements'], 1)
                with sqlite3.connect(':memory:') as baseline:
                    db.backup(baseline)
                    db.execute("UPDATE ranked_refs SET player_sides_json=?", (json.dumps({'123': None}),))
                    db.commit()
                    with patch('tools.ranked_sides.clips', return_value=({}, [])):
                        result = run(root)
                    item = result['evidence'][0]['comparisons'][0]
                    self.assertIsNone(item['recorded_side'])
                    self.assertEqual(item['score_evidence']['side'], 2)
                    self.assertEqual(dict(db.execute('SELECT replay_id,player_sides_json FROM ranked_refs')),
                                     {'R1': json.dumps({'123': None})})
                    self.check_invalid_sources(root, db, baseline)

    def check_invalid_sources(self, root, db, baseline):
        for stmt in ("UPDATE ranked_tracks SET parser_sha='invalid'",
                     "UPDATE reports SET source_sha256='stale'",
                     "DELETE FROM sources", "DELETE FROM ranked_tracks", "DELETE FROM ranked_refs",
                     """UPDATE ranked_refs SET player_sides_json='{"123": 1}'""",
                     """UPDATE ranked_refs SET player_sides_json='{"999": 2}'"""):
            with self.subTest(stmt=stmt):
                baseline.backup(db)
                db.execute(stmt)
                db.commit()
                with self.assertRaises(ValueError):
                    run(root)
