import csv
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from tools import official_normal_check as check
from tools.training_export import SCHEMA


class NormalCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.database = self.root/'training.sqlite3'
        self.db = sqlite3.connect(self.database)
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        self.official = dict(schema='footwork.official-frames.v1', game_build=None,
                             version_status='unverified', pages=[], rows=[])

    def trial(self, sha='a', *, style='modern', mask=18, startup=5, slot=1):
        self.db.execute(
            'INSERT INTO trials (sha,file,build,character,style,slot,opponent,opponent_style,'
            'mask,press_frames,frames,onset_id,first_strike) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (sha, sha+'.json.gz', 'steam-build:26450656', 1, style, slot, 10, 'classic',
             mask, 2, 12, 635, startup))
        rect = dict(left=0.1, right=0.3, bottom=0, top=0.2, type_flag=1)
        for tick in range(-2, 10):
            for s in (1, 2):
                actor = s == slot
                attacking = actor and tick >= 0
                strike = attacking and tick == startup-1
                readback = mask if actor and tick in (0, 1) else 0
                self.db.execute(
                    'INSERT INTO frames (sha,tick,slot,source,game_frame,paused,character,style,'
                    'facing_right,action_id,action_frame,state,hitstop,hitstun,blockstun,'
                    'input_absolute,input_relative,y,boxes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (sha, tick, s, 100+tick, 200+tick, int(tick == -2),
                     1 if actor else 10, style if actor else 'classic', int(s==1),
                     635 if attacking else 1, tick if attacking else 1,
                     'ATCK' if attacking else 'FOOTWORK', 0, 0, 0, readback, readback, 0,
                     json.dumps(dict(complete=True, errors=0, hurt=[], other=[], strike=[rect] if strike else []))))
        self.db.commit()

    def move(self, command, *, style='modern', character=1, name='Crouching Light Kick',
             startup=5, conditions=(), category='Normal Moves', tokens=None):
        source = f'{character}-{style}-sha'
        page = next((p for p in self.official['pages'] if p['source_sha256']==source), None)
        if page is None:
            page = dict(character_id=character, slug=f'fighter-{character}', style=style,
                        source_sha256=source, source_file=f'{style}.html',
                        source_url=f'https://www.streetfighter.com/6/zh-hans/character/fighter-{character}/frame',
                        row_count=0)
            self.official['pages'].append(page)
        page['row_count'] += 1
        if tokens is None:
            tokens = [dict(kind='direction' if part.isdigit() else 'operator' if part in ('+', '>') else 'button',
                           value=part) for part in command.replace('+', ' + ').split()]
        row = dict(name=name, command=command, conditions=list(conditions), tokens=tokens,
                   category=category, character_id=character, style=style, slug=page['slug'],
                   row=page['row_count'], source_sha256=source, startup=startup, recovery=10,
                   active_segments=[[startup or 5, (startup or 5)+1]],
                   hit_advantage=2, block_advantage=-2, damage=200,
                   raw=dict(startup=str(startup), active='5-6', recovery='10',
                            hit_advantage='2', block_advantage='-2', damage='200'))
        self.official['rows'].append(row)
        return row

    def rows(self):
        return check.compare(self.official, self.database)['trials']

    def test_exact_relative_input_and_first_rectangle_on_left_facing_slot(self):
        self.trial(slot=2)
        self.move('2+L > 2+L', name='Crouching Light Punch', startup=4)
        self.move('2+L', name='Crouching Light Kick')
        self.move('2+L', name='Unique move', category='Unique Attacks')
        self.move('2+L', character=2, name='Other character')
        self.move('2+LP', style='classic', name='Classic Crouching Light Punch')
        row = self.rows()[0]
        self.assertEqual(row['status'], 'match')
        self.assertEqual(row['relative_command'], '2+L')
        self.assertEqual(row['observation']['first_strike_tick'], 4)
        self.assertEqual(row['observation']['first_strike_source_frame'], 104)
        self.assertFalse(row['observation']['facing_right'])
        ref = row['mapping']['official']
        self.assertEqual(ref['name'], 'Crouching Light Kick')
        self.assertEqual(ref['row'], 2)
        self.assertEqual([ref[k] for k in check.FIELDS], [5, '5-6', 10, 2, -2])
        self.assertEqual(len(row['mapping']['candidates']), 1)

    def test_missing_style_and_ambiguous_conditions(self):
        self.trial()
        self.move('2+LP', style='classic')
        self.assertEqual(self.rows()[0]['status'], 'official_page_missing')
        self.move('2+L > 2+L')
        self.assertEqual(self.rows()[0]['status'], 'official_move_missing')
        self.move('2+L', conditions=['[Chain combo]'])
        self.assertEqual(self.rows()[0]['status'], 'official_condition_unresolved')
        self.move('2+L')
        item = self.rows()[0]
        self.assertEqual(item['status'], 'ambiguous_official_move')
        self.assertIsNone(item['startup_delta'])
        self.assertEqual(len(item['mapping']['candidates']), 2)
        self.assertNotIn('official', item['mapping'])

    def test_grounded_input_excludes_jump_and_retains_unverified_version(self):
        self.trial(mask=16, startup=7)
        self.move('L', name='Standing Light Punch', startup=5)
        self.move('L', name='Jumping Light Punch', startup=4, conditions=['(During a jump)'])
        report = check.compare(self.official, self.database)
        row = report['trials'][0]
        self.assertEqual(row['status'], 'mismatch')
        self.assertEqual(row['startup_delta'], 2)
        self.assertIsNone(report['official_game_build'])
        self.assertEqual(report['official_version_status'], 'unverified')

    def test_unknown_or_incorrect_observation_never_compares(self):
        self.trial()
        row = self.move('2+L', startup=None)
        self.assertEqual(self.rows()[0]['status'], 'official_startup_unknown')
        row['startup'] = 5
        self.db.execute('UPDATE trials SET first_strike=6')
        self.db.commit()
        self.assertEqual(self.rows()[0]['status'], 'invalid_observation')
        self.db.execute('UPDATE trials SET first_strike=5')
        self.db.execute('UPDATE frames SET input_relative=0 WHERE slot=1 AND tick=0')
        self.db.commit()
        item = self.rows()[0]
        self.assertEqual(item['status'], 'invalid_observation')
        self.assertIsNone(item['startup_delta'])

    def test_attack_clock_and_first_strike_freeze(self):
        self.trial()
        self.move('2+L')
        for tick,field,value in [(2,'state','FOOTWORK'),(2,'action_frame',44),(4,'hitstop',5),
                                 (4,'hitstun',10),(-1,'action_id',635)]:
            query=f'UPDATE frames SET {field}=? WHERE slot=1 AND tick=?'
            original=self.db.execute(f'SELECT {field} FROM frames WHERE slot=1 AND tick=?',(tick,)).fetchone()[0]
            self.db.execute(query,(value,tick))
            self.db.commit()
            self.assertEqual(self.rows()[0]['status'],'invalid_observation')
            self.db.execute(query,(original,tick))
            self.db.commit()
        self.db.execute("UPDATE trials SET metadata=?", (json.dumps({'trial':{'route':'236+L'}}),))
        self.db.commit()
        self.assertEqual(self.rows()[0]['status'],'unsupported_input')

    def test_incomplete_rectangles_and_discontinuous_clock(self):
        self.trial()
        self.move('2+L')
        self.db.execute('UPDATE frames SET source=99 WHERE tick=1')
        self.db.commit()
        self.assertEqual(self.rows()[0]['status'], 'invalid_observation')
        self.db.execute('UPDATE frames SET source=101 WHERE tick=1')
        self.db.execute('UPDATE frames SET boxes=? WHERE tick=2 AND slot=1',
                        (json.dumps(dict(complete=False, errors=1)),))
        self.db.commit()
        self.assertEqual(self.rows()[0]['status'], 'invalid_observation')

    def test_freeze_at_first_attack_rectangle_preserves_startup_but_earlier_freeze_invalidates(self):
        self.trial()
        self.move('2+L')
        self.db.execute('UPDATE frames SET hitstop=11 WHERE tick=4')
        self.db.commit()
        row = self.rows()[0]
        self.assertEqual(row['status'], 'match')
        self.assertEqual(row['observation']['first_strike_hitstop'], [11, 11])
        self.db.execute('UPDATE frames SET hitstop=1 WHERE tick=3 AND slot=2')
        self.db.commit()
        self.assertEqual(self.rows()[0]['status'], 'invalid_observation')

    def test_official_source_binding_and_read_only_report(self):
        self.trial(style='classic', mask=18)
        row = self.move('2+LP', style='classic')
        row['character_id'] = 2
        with self.assertRaises(ValueError):
            self.rows()
        row['character_id'] = 1
        official_path = self.root/'official-frames.json'
        official_path.write_text(json.dumps(self.official))
        before = self.database.read_bytes()
        report = check.export(official_path, self.database, self.root/'out')
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(report['summary'], {'match': 1})
        with (self.root/'out'/'official-normal-check.csv').open(encoding='utf-8-sig') as f:
            exported = list(csv.DictReader(f))
        self.assertEqual(exported[0]['official_startup'], '5')
        self.assertEqual(exported[0]['official_source_sha256'], '1-classic-sha')
        self.assertEqual(exported[0]['official_raw_block_advantage'], '-2')
        self.assertEqual(json.loads((self.root/'out'/'official-normal-check.json').read_text()), report)


if __name__ == '__main__':
    unittest.main()
