import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zlib

from tools.archive_io import digest, encode
from tools import import_sfstats
from tools.ranked_decisions import clips, run


def document():
    rounds = [{'round': 0, 'startFrame': 10, 'endFrame': 99},
              {'round': 1, 'startFrame': 110, 'endFrame': 190}]
    players = []
    for side in (1, 2):
        players.append({'player': side, 'actions': [[0, 1, 10], [10, 600, 90], [100, 1, 10], [110, 601, 81]],
                        'inputs': [[0, 0]], 'hp': [[0, 10000], [126, 9000]],
                        'drive': [[0, 60000]], 'super': [[0, 0]], 'x': [[0, side * 5]],
                        'marks': [[128, 'antiAir']], 'airborne': [], 'stun': [], 'burnout': [], 'cornered': []})
    actions = [{'round': 1, 'frame': 115, 'endFrame': 130, 'player': 1, 'actionId': 601,
                'mechanic': 'normal', 'seconds': round(115 / 60, 3)},
               {'round': 1, 'frame': 117, 'endFrame': 131, 'player': 2, 'actionId': 650,
                'mechanic': 'normal', 'seconds': round(117 / 60, 3)}]
    health = [{'round': 1, 'frame': 116, 'player': 2, 'healthAfter': 9000, 'seconds': round(116 / 60, 3)}]
    scenario = {'round': 1, 'frame': 125, 'contactFrame': 120, 'origin': 'block', 'outcome': {'frame': 155}}
    return {'source': {'truncated': False}, 'identity': {'replay_id': 'TESTABCDE'},
            'clocks': {'report_events': {'video_offset_seconds_raw': 0}},
            'observations': {'timeline': {'source': {'fps': 60, 'frameOffsetSeconds': -10 / 60,
                'rounds': rounds, 'players': players, 'truncated': False,
                'available': {'simFrames': True, 'inputs': True}}},
                'actions': {'source': {'events': actions}}, 'health_events': {'source': health},
                'input_transitions': {'source': {'events': []}}, 'combos': {'source': []},
                'scenarios': {'source': {'records': [scenario], 'available': {'gt': False}}}}}


class RankedDecisionsTests(unittest.TestCase):
    def test_later_round_uses_first_round_offset_and_exact_action(self):
        summary, result = clips(document(), [{'character': 'ingrid', 'account': '1000000000', 'side': 1}])
        self.assertEqual(summary['counts']['action_clock_match'], 2)
        self.assertEqual(summary['counts']['action_content_match'], 1)
        self.assertEqual(summary['counts']['action_content_conflict'], 1)
        self.assertEqual(summary['discrepancies'][0]['capture_frame'], 127)
        decision = next(c for c in result if c['kind'] == 'action_normal')
        self.assertEqual(decision['anchor_capture_frame'], 125)
        self.assertEqual(decision['source_capture_interval'], [110, 170])
        self.assertEqual(decision['states_at_capture_frames']['1']['125']['actions'], [110, 601, 81])
        self.assertEqual(summary['counts']['health_content_match'], 1)
        scenario = next(c for c in result if c['kind'] == 'scenario_block')
        self.assertEqual(scenario['anchor_capture_frame'], 125)
        self.assertIn('120', scenario['states_at_capture_frames']['1'])
        self.assertFalse(summary['native_frame_alignment_verified'])
        self.assertFalse(summary['game_timer_available'])

    def test_unknown_assignment_keeps_context_but_no_actor_action_clips(self):
        summary, result = clips(document(), [{'character': 'ingrid', 'account': '1000000000', 'side': None}])
        self.assertEqual(summary['counts']['action_content_match'], 1)
        self.assertFalse(any(c['kind'] == 'action_normal' for c in result))
        self.assertTrue(any(c['kind'] == 'scenario_block' for c in result))
        self.assertEqual(sum(c['kind'] == 'mark_antiAir' for c in result), 2)

    def test_invalid_source_continuity_or_clock_rejected(self):
        doc = document()
        doc['observations']['timeline']['source']['players'][0]['actions'][1][2] -= 1
        with self.assertRaisesRegex(ValueError, 'gap or overlap'):
            clips(doc, [])
        doc = document()
        doc['clocks']['report_events']['video_offset_seconds_raw'] = 1
        with self.assertRaisesRegex(ValueError, 'clock relation'):
            clips(doc, [])

    def test_output_failure_does_not_publish_partial_audit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            ranked = root / 'ranked'
            ranked.mkdir()
            source = ranked / 'source.html'
            source.write_bytes(b'original source')
            doc = document()
            doc['source']['sha256'] = sha = digest(source.read_bytes())
            doc['identity']['players'] = [{'source_character_id': 32}, {'source_character_id': 10}]
            payload = zlib.compress(encode(doc).encode())
            parser = digest(Path(import_sfstats.__file__).read_bytes())
            version = digest(encode([parser, None, 'utc']).encode())
            rid = doc['identity']['replay_id']
            with sqlite3.connect(ranked / 'ranked.sqlite3') as db:
                db.executescript("""
                    CREATE TABLE ranked_refs(character,replay_id,player_sides_json);
                    CREATE TABLE ranked_tracks(replay_id,source_sha,parser_sha,payload_sha,observations_zlib);
                    CREATE TABLE sources(sha256,path,url,received_utc);
                    CREATE TABLE reports(replay_id,source_sha256,row_json);
                """)
                db.execute('INSERT INTO ranked_refs VALUES (?,?,?)', ('ingrid', rid, json.dumps({'1000000000': 1})))
                db.execute('INSERT INTO ranked_tracks VALUES (?,?,?,?,?)', (rid, sha, version, digest(payload), payload))
                db.execute('INSERT INTO sources VALUES (?,?,?,?)', (sha, str(source), None, 'utc'))
                db.execute('INSERT INTO reports VALUES (?,?,?)', (rid, sha, json.dumps({'source_complete': True})))
            audit = ranked / 'decision-audit.json'
            audit.write_bytes(b'previous published audit')
            with patch('gzip.GzipFile.write', side_effect=OSError('disk full')):
                with self.assertRaisesRegex(OSError, 'disk full'):
                    run(root)
            self.assertEqual(audit.read_bytes(), b'previous published audit')
            self.assertEqual(list(ranked.glob('decision-clips-*.jsonl.gz')), [])
