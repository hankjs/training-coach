import copy
import hashlib
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / 'tools/sync_data.py'
spec = importlib.util.spec_from_file_location('sync_data_tested', MODULE)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class DataSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.vendor = self.root / 'vendor'
        self.state = self.root / 'state'
        self.output = self.root / 'runtime/knowledge_pack.json'
        self.sources = {
            'fat': {'repository': 'D4RKONION/FAT', 'revision': 'a' * 40, 'change_path': 'data', 'license': 'GPL-3.0'},
            'sf6_tools': {'repository': 'Wael3rd/SF6_Tools', 'revision': 'a' * 40, 'change_path': 'data', 'license': 'MIT'}}
        self.raw = {
            'FAT/SF6FrameData.json': {'Ingrid': {'moves': {'Normal': {'LP': {'startup': '4(5)', 'moveName': 'LP'}}}}},
            'FAT/SF6GameDetails.json': {'fullName': 'Street Fighter 6'},
            'FAT/SF6Combos.json': {'Ingrid': {'Meterless': [{'input': '2LP, 2LP', 'notes': 'Standing only', 'dmg': '900'}]}},
            'SF6_Tools/Ingrid.json': {'_meta': {'note': 'metadata'}, '600': {'classic_command': {'display': 'LP'}, 'simple_command': None}}}
        self.files = []
        for local, value in self.raw.items():
            data = sync.encoded(value)
            path = self.vendor / local
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            row = {'source': 'fat' if local.startswith('FAT/') else 'sf6_tools', 'local': local,
                   'path': local, 'sha256': hashlib.sha256(data).hexdigest()}
            if row['source'] == 'sf6_tools':
                row.update(character='Ingrid', character_id='32')
            self.files.append(row)
        self.lock = self.root / 'sources.lock.json'
        self.lock.write_bytes(sync.encoded({'schema': 1, 'sources': self.sources, 'files': self.files}))

    def args(self, *extra):
        return sync.parser().parse_args(['--lock', str(self.lock), '--vendor', str(self.vendor),
                                        '--state', str(self.state), '--output', str(self.output), *extra])

    def get(self, url):
        local = url.split('/' + 'a' * 40 + '/', 1)[1]
        return sync.encoded(self.raw[local])

    def test_offline_build_has_routes_conditions_and_no_fabricated_verification(self):
        pack, _ = sync.execute(self.args())
        self.assertEqual(pack['coverage']['routes'], 1)
        self.assertEqual(pack['routes'][0]['notes'], 'Standing only')
        self.assertFalse(pack['routes'][0]['executable'])
        self.assertIsNone(pack['moves'][0]['runtime_action_id'])
        self.assertEqual(pack['moves'][0]['raw']['startup'], '4(5)')
        self.assertIsNone(pack['downloaded_at'])  # Do not invent an unknown earlier download time.

    def test_structural_modern_inputs_keep_provenance_without_promoting_verification(self):
        route = {'profile': 'sprt', 'raw_button_mask': 16, 'raw_direction_inputs': [],
                 'visible_direction': '2', 'confidence': 'direct_structural',
                 'source': 'bcm_profile', 'direct_evidence': True}
        section = {'display': '2+弱', 'routes': [route]}
        self.assertEqual(sync.input_routes(section), [route])
        section['routes'].append({'profile': 'assist_combo', 'raw_button_mask': 0,
                                  'assist_combo_evidence': True})
        self.assertTrue(sync.input_routes(section)[1]['assist_combo_evidence'])
        with self.assertRaises(ValueError):
            sync.input_routes({'routes': [route] * 65})
        with self.assertRaises(ValueError):
            sync.input_routes({'routes': [{'raw_direction_inputs': '236'}]})
        with self.assertRaises(ValueError):
            sync.input_routes({'routes': {}})

    def test_action_level_routes_keep_original_evidence_names_and_do_not_read_only_display_sections(self):
        row = {'classic_command': {'display': 'LK'}, 'motion_command': {'display': '弱'},
               'routes': [{'profile': 'sprt', 'raw_button_mask': 16, 'raw_direction_inputs': [],
                           'inheritance_evidence': True, 'charge_context_evidence': True,
                           'super_shortcut_direction_evidence': True, 'rebind_evidence': False}]}
        raw = {'SF6_Tools/Ingrid.json': sync.encoded({'612': row})}
        catalog = sync.command_catalog(raw, {'files': [{'local': 'SF6_Tools/Ingrid.json',
                                                       'character_id': '32', 'character': 'Ingrid'}]}, self.sources)
        route = catalog['characters']['32']['actions']['612']['modern_routes'][0]
        for key in ('inheritance_evidence', 'charge_context_evidence', 'super_shortcut_direction_evidence'):
            self.assertTrue(route[key])
        self.assertFalse(route['rebind_evidence'])
        self.assertNotIn('inherited_evidence', route)

    def test_actual_downloads_and_previous_success_times_are_retained(self):
        first, _ = sync.execute(self.args('--fetch', '--pinned', '--force'), self.get)
        second, report = sync.execute(self.args('--fetch', '--pinned', '--force'), self.get)
        self.assertEqual(second['previous_downloaded_at'], first['downloaded_at'])
        self.assertEqual(second['window']['since'], first['window']['until'])
        self.assertTrue(all(row['downloaded_at'] and row['previous_downloaded_at'] for row in report['files']))
        self.assertEqual(len((self.state / 'history.jsonl').read_text().splitlines()), 2)

    def test_failure_preserves_runtime_and_last_success(self):
        sync.execute(self.args('--fetch', '--pinned', '--force'), self.get)
        before = self.output.read_bytes()
        success = (self.state / 'last-success.json').read_bytes()
        def fail(url):
            raise OSError('offline')
        with self.assertRaises(OSError):
            sync.execute(self.args('--fetch', '--pinned', '--force'), fail)
        self.assertEqual(self.output.read_bytes(), before)
        self.assertEqual((self.state / 'last-success.json').read_bytes(), success)
        self.assertEqual(json.loads((self.state / 'history.jsonl').read_text().splitlines()[-1])['status'], 'failed')

    def test_offline_and_cached_fetch_do_not_replace_previous_download_time(self):
        first, _ = sync.execute(self.args('--fetch', '--pinned', '--force'), self.get)
        second, _ = sync.execute(self.args('--fetch', '--pinned', '--force'), self.get)
        for extra in [(), ('--fetch', '--pinned')]:
            pack, _ = sync.execute(self.args(*extra), self.get)
            self.assertEqual(pack['downloaded_at'], second['downloaded_at'])
            self.assertEqual(pack['previous_downloaded_at'], first['downloaded_at'])

    def test_bad_payload_cannot_partially_overwrite_sources(self):
        before = {s['local']: (self.vendor / s['local']).read_bytes() for s in self.files}
        with self.assertRaises(ValueError):
            sync.execute(self.args('--fetch', '--pinned', '--force'), lambda _: b'[]')
        for name, data in before.items():
            self.assertEqual((self.vendor / name).read_bytes(), data)

    def test_time_window_is_utc_and_is_sent_to_both_source_queries(self):
        calls = []
        def records(source, until, since=None):
            calls.append((until, since))
            return [{'revision': 'a' * 40, 'updated_at': '2026-01-02T00:00:00Z'}]
        with patch.object(sync, 'commits', records):
            pack, _ = sync.execute(self.args('--fetch', '--since', '2026-01-01T08:00:00+08:00', '--until', '2026-01-03'))
        self.assertEqual(pack['window']['since'], '2026-01-01T00:00:00Z')
        self.assertIn(('2026-01-03T00:00:00Z', '2026-01-01T00:00:00Z'), calls)
        self.assertEqual(len(calls), 4)

    def test_backwards_or_future_windows_are_rejected(self):
        for values in [('--since', '2026-01-03', '--until', '2026-01-01'), ('--until', '2099-01-01')]:
            with self.assertRaises(ValueError):
                sync.execute(self.args(*values))

    def test_pinned_bootstrap_cannot_silently_ignore_explicit_dates(self):
        with self.assertRaises(ValueError):
            sync.execute(self.args('--fetch', '--pinned', '--since', '2020-01-01'))

    def test_success_keeps_previous_valid_runtime_backup(self):
        sync.execute(self.args())
        before = self.output.read_bytes()
        sync.execute(self.args())
        self.assertEqual(self.output.with_suffix('.previous.json').read_bytes(), before)


def lua_literal(value):
    if value is None:
        return 'nil'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return '{' + ','.join(lua_literal(item) for item in value) + '}'
    return '{' + ','.join('[' + lua_literal(str(key)) + ']=' + lua_literal(item)
                          for key, item in value.items()) + '}'


@unittest.skipUnless(shutil.which('luajit'), 'LuaJIT is required for the actual vendor-to-runtime regression')
class VendorRuntimeInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = MODULE.parents[1]
        lock = sync.loads((cls.root / 'data/vendor/sources.snapshot.json').read_bytes())
        raw = {item['local']: (cls.root / 'data/vendor' / item['local']).read_bytes() for item in lock['files']}
        cls.command_sources = {item['character_id']: sync.loads(raw[item['local']])
                               for item in lock['files'] if 'character_id' in item}
        cls.pack = sync.normalize(raw, lock, lock['sources'], {}, None, None)
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.fixture = Path(cls.temp.name)
        for cid, key in cls.pack['curriculum']['by_id'].items():
            curriculum = copy.deepcopy(cls.pack['curriculum'])
            curriculum.update(characters={key: curriculum['characters'][key]}, by_id={cid: key}, order=[key])
            pack = {'curriculum': curriculum, 'commands': {'characters': {cid: cls.pack['commands']['characters'][cid]}}}
            (cls.fixture / (cid + '.lua')).write_text('return ' + lua_literal(pack))

    def run_lua(self, source):
        script = self.fixture / 'check.lua'
        script.write_text("package.path='./reframework/autorun/?.lua;'..package.path\n" + source)
        result = subprocess.run([shutil.which('luajit'), str(script), str(self.fixture)],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_actual_ingrid_modern_normals_compile_direct_routes_and_assist_stays_uncompiled(self):
        self.run_lua("""
local p=dofile(arg[1]..'/32.lua')
local a=require('FootworkCoach/lesson_adviser').new({},p,p.commands)
local rows=a:normal_options({character=32,style='modern'},nil)
local by_name={};for _,row in ipairs(rows)do by_name[row.title]=row end
for name,mask in pairs({['Stand LP']=16,['Stand LK']=16,['Crouch LP']=18,['Crouch MK']=130})do
    local row=assert(by_name[name],name..' missing')
    local plan=assert(row.plan,name..' direct structural route was lost during normalization')
    assert(plan.steps[1].relative_mask==mask,name..' input mask mismatch')
    assert(plan.source=='direct_structural_reference'and plan.runtime_verified==false)
end
local Commands=require('FootworkCoach/lesson_commands')
local source=p.commands.characters['32'].actions['600'].modern_routes[1]
assert(source.profile=='assist_combo'and source.raw_button_mask==0)
assert(Commands.modern(p.commands.characters['32'].actions['600'].modern_routes)==nil,'assist input was guessed')
local lp=p.commands.characters['32'].actions['601'].modern_routes[1]
assert(lp.profile=='sprt'and lp.direct_evidence==true and lp.confidence=='direct_structural')
assert(lp.raw_button_mask==16 and lp.assist_combo_evidence==false)
local lk=p.commands.characters['32'].actions['612'].modern_routes[1]
assert(lk.profile=='sprt'and lk.inheritance_evidence==false and lk.charge_context_evidence==false
    and lk.super_shortcut_direction_evidence==false)
""")

    def test_actual_inheritance_charge_and_shortcut_evidence_survives_and_prevents_simple_compilation(self):
        fields = ('inheritance_evidence', 'charge_context_evidence', 'super_shortcut_direction_evidence')
        totals = dict.fromkeys(fields, 0)
        for cid, actions in self.command_sources.items():
            normalized = self.pack['commands']['characters'][cid]['actions']
            for aid, action in actions.items():
                if aid.startswith('_'):
                    continue
                source_routes = action.get('routes') or []
                self.assertEqual(len(normalized[aid]['modern_routes']), len(source_routes))
                for source, route in zip(source_routes, normalized[aid]['modern_routes']):
                    for field in fields:
                        if field in source:
                            self.assertIn(field, route, (cid, aid, field))
                            self.assertEqual(route[field], source[field], (cid, aid, field))
                        if source.get(field) is True:
                            totals[field] += 1
        self.assertTrue(all(count > 0 for count in totals.values()))
        ids = sorted(self.pack['curriculum']['by_id'], key=int)
        self.run_lua("""
local Commands=require('FootworkCoach/lesson_commands')
local fields=""" + lua_literal(list(fields)) + """
local counts={};for _,field in ipairs(fields)do counts[field]=0 end
for _,cid in ipairs(""" + lua_literal(ids) + """)do
    local p=dofile(arg[1]..'/'..cid..'.lua')
    for _,action in pairs(p.commands.characters[cid].actions)do
        for _,route in ipairs(action.modern_routes)do
            for _,field in ipairs(fields)do if route[field]==true then
                counts[field]=counts[field]+1
                assert(Commands.modern({route})==nil,field..' route became a simple direct input')
            end end
        end
    end
end
for _,field in ipairs(fields)do assert(counts[field]>0,field..' evidence was lost before Lua')end
""")

    def test_actual_all_character_direct_route_sample_never_promotes_counter_authority(self):
        ids = sorted(self.pack['curriculum']['by_id'], key=int)
        output = self.run_lua("""
local Adviser=require('FootworkCoach/lesson_adviser')
local ids=""" + lua_literal(ids) + """
for _,cid in ipairs(ids)do
    local p=dofile(arg[1]..'/'..cid..'.lua');local a=Adviser.new({},p,p.commands)
    local rows=a:normal_options({character=tonumber(cid),style='modern'},nil);local count=0
    for _,row in ipairs(rows)do if row.plan then
        count=count+1;assert(row.certainty=='conditional_reference')
        assert(row.plan.runtime_verified==false and row.plan.source=='direct_structural_reference')
    end end
    print(cid..'\\t'..p.commands.characters[cid].name..'\\t'..count)
end
""")
        rows = [line.split('\t') for line in output.splitlines()]
        counts = {cid: int(count) for cid, _, count in rows}
        self.assertEqual(len(counts), 31)
        self.assertGreaterEqual(counts['32'], 3)
        self.assertGreaterEqual(sum(count > 0 for count in counts.values()), 20)
        self.assertGreaterEqual(sum(counts.values()), 80)
        print('Actual vendor → normalize → Lua Modern normal recipes: '
              f'{sum(counts.values())} source attempts across {sum(v > 0 for v in counts.values())}/31 mapped characters; '
              'counter verification remains 0.')


if __name__ == '__main__':
    unittest.main()
