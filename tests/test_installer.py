"""Exercise the actual installer CLI against isolated Steam/game directories."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.package = self.base / 'package'
        self.home = self.base / 'home'
        self.home.mkdir()
        tools = self.package / 'tools'
        tools.mkdir(parents=True)
        shutil.copy2(ROOT / 'tools/install_steamdeck.py', tools / 'install_steamdeck.py')
        self.entry = Path('reframework/autorun/FootworkCoach.lua')
        self.data_rel = Path('reframework/data/FootworkCoach')
        self.write(self.package / self.entry, b'-- new public runtime\n')
        self.write(self.package / self.data_rel / 'knowledge_pack.json', b'{"public":true}\n')
        self.game = self.base / 'Steam/steamapps/common/Street Fighter 6'
        self.game.mkdir(parents=True)
        self.write(self.game / 'StreetFighter6.exe', b'fake executable; never launched')
        self.write(self.game / 'dinput8.dll', b'fake REFramework; never loaded')
        self.manifest = self.game.parent.parent / 'appmanifest_1364780.acf'
        self.write(self.manifest, b'"AppState" { "appid" "1364780" "buildid" "26450656" }')
        self.support = self.base / 'support'

    @staticmethod
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)

    def install(self, success=True):
        env = dict(os.environ, HOME=str(self.home))
        result = subprocess.run([sys.executable, str(self.package / 'tools/install_steamdeck.py'),
                                 '--game-dir', str(self.game), '--support-dir', str(self.support), '--no-updater'],
                                env=env, capture_output=True, text=True, timeout=15)
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        return result

    def test_private_capture_and_database_are_never_installed(self):
        files = {'measure-1.json': b'{}', 'renamed.json': b'{"frames":[],"trial":{},"summary":{}}',
                 'evidence.sqlite3': b'private', 'coach-evidence/derived/meta.json': b'{}',
                 'renamed-profile.json': b'{"schema":"footwork-coach.lesson-profiles.v1"}'}
        for name,data in files.items():
            self.write(self.package / self.data_rel / name,data)
        self.install()
        for name in files:
            self.assertFalse((self.game / self.data_rel / name).exists())

    def test_first_install_initializes_valid_empty_local_files_without_bundling_user_evidence(self):
        # Even a developer's accidental machine-local source files cannot seed
        # the recipient's preferences, evidence, history, or installation ID.
        for name in ('lesson_profiles.json', 'lesson_config.json', 'update_status.json',
                     'install_environment.json', 'input_calibration.json'):
            self.write(self.package / self.data_rel / name, b'{"personal":"must not ship"}')
        report = self.install()
        data = self.game / self.data_rel
        self.assertEqual(json.loads((data / 'lesson_profiles.json').read_text()),
                         {'schema': 'footwork-coach.lesson-profiles.v1', 'profiles': []})
        self.assertEqual(json.loads((data / 'lesson_config.json').read_text()), {'schema': 2})
        status = json.loads((data / 'update_status.json').read_text())
        self.assertEqual(status['schema'], 'footwork-coach.update.v1')
        self.assertEqual(status['phase'], 'idle')
        self.assertTrue(status['cached_data_available'])
        environment = json.loads((data / 'install_environment.json').read_text())
        self.assertEqual(environment, {'schema': 'footwork-coach.install-environment.v1',
                                       'steam_build_id': '26450656'})
        self.assertEqual(json.loads((data / 'input_calibration.json').read_text()),
                         {'schema': 'footwork-coach.input-calibration.v1', 'build': 'steam-build:26450656',
                          'samples': {}, 'rejected_combinations': 0})
        self.assertEqual(len(report['initialized']), 4)
        self.assertEqual((self.game / self.entry).read_bytes(), b'-- new public runtime\n')
        self.assertFalse(report['updater'])
        self.assertFalse(self.support.exists())
        self.assertFalse((self.home / '.config/systemd/user').exists())

    def test_upgrade_preserves_nonempty_user_state_byte_for_byte_including_invalid_json(self):
        originals = {
            'lesson_config.json': b'{"schema":2,"mode":"coach","side":2}\n',
            'lesson_profiles.json': b'{"schema":"footwork-coach.lesson-profiles.v1","profiles":["personal sample"]}',
            'lesson_observations.json': b'{"records":[{"private":true}]}',
            'user_config.json': b'{"private":"legacy preferences"}',
            'last_session.json': b'{"private":"saved state"}',
            'update_status.json': b'not valid JSON, but nonempty user state',
            'input_calibration.json': b'{"schema":"footwork-coach.input-calibration.v1","private":"local mapping"}',
        }
        for name, value in originals.items():
            self.write(self.game / self.data_rel / name, value)
            self.write(self.package / self.data_rel / name, b'{"replacement":"forbidden"}')
        report = self.install()
        self.assertEqual(report['initialized'], [])
        for name, value in originals.items():
            self.assertEqual((self.game / self.data_rel / name).read_bytes(), value, name)
        # There is no false backup implying these private files were replaced.
        backup = Path(report['backup'])
        self.assertFalse((backup / self.data_rel / 'lesson_profiles.json').exists())

    def test_empty_local_files_are_backed_up_and_repaired_with_valid_defaults(self):
        names = ('lesson_profiles.json', 'lesson_config.json', 'update_status.json', 'input_calibration.json')
        for name in names:
            self.write(self.game / self.data_rel / name, b'')
        report = self.install()
        self.assertEqual(len(report['initialized']), len(names))
        for name in names:
            self.assertIsInstance(json.loads((self.game / self.data_rel / name).read_text()), dict)
            self.assertEqual((Path(report['backup']) / self.data_rel / name).read_bytes(), b'')

    def test_runtime_and_machine_identity_replacements_have_reviewable_backups(self):
        old_runtime, old_env = b'-- previous runtime\n', b'{"steam_build_id":"old-build"}\n'
        self.write(self.game / self.entry, old_runtime)
        self.write(self.game / self.data_rel / 'install_environment.json', old_env)
        self.write(self.game / 'reframework/autorun/UnrelatedMod.lua', b'-- user mod\n')
        report = self.install()
        backup = Path(report['backup'])
        self.assertEqual((backup / self.entry).read_bytes(), old_runtime)
        self.assertEqual((backup / self.data_rel / 'install_environment.json').read_bytes(), old_env)
        receipt = json.loads((backup / 'installed.json').read_text())
        self.assertEqual(receipt['game'], str(self.game.resolve()))
        self.assertIn(str(self.entry), receipt['files'])
        self.assertIn(str(self.data_rel / 'install_environment.json'), receipt['files'])
        self.assertEqual((self.game / 'reframework/autorun/UnrelatedMod.lua').read_bytes(), b'-- user mod\n')

    def test_qa_session_and_previous_artifacts_are_never_installed(self):
        excluded = ['reframework/autorun/AAA_FootworkCoachQA.lua', 'reframework/autorun/ZZ_capture.lua',
                    'reframework/autorun/QA-smoke.lua', 'reframework/autorun/qa-hook.lua',
                    'reframework/data/FootworkCoach/session-one.json',
                    'reframework/data/FootworkCoach/knowledge_pack.previous.json',
                    'reframework/data/FootworkCoach/sessions/record.json',
                    'reframework/data/FootworkCoach/qa/snapshot.json',
                    'reframework/data/FootworkCoach/diagnostics/addresses.json']
        for name in excluded:
            self.write(self.package / name, b'private QA observation')
        for name, schema in (('renamed-calibration.json', 'footwork-coach.input-calibration.v1'),
                             ('renamed-mapping.json', 'footwork-coach.input-mapping.v1')):
            rel = str(self.data_rel / name)
            excluded.append(rel)
            self.write(self.package / rel, json.dumps({'schema': schema, 'private': True}).encode())
        report = self.install()
        receipt = json.loads((Path(report['backup']) / 'installed.json').read_text())
        for name in excluded:
            self.assertFalse((self.game / name).exists(), name)
            self.assertNotIn(name, receipt['files'])

    def test_unknown_or_missing_build_manifest_does_not_invent_a_machine_build(self):
        self.manifest.unlink()
        self.install()
        environment = self.game / self.data_rel / 'install_environment.json'
        self.assertFalse(environment.exists())
        self.assertEqual(json.loads((self.game / self.data_rel / 'input_calibration.json').read_text())['build'], 'unverified')
        self.write(self.manifest, b'"AppState" { "buildid" "not-a-build" }')
        self.install()
        self.assertFalse(environment.exists())
        self.write(environment, b'{"steam_build_id":"existing-local-marker"}')
        self.install()
        self.assertEqual(environment.read_bytes(), b'{"steam_build_id":"existing-local-marker"}')

    def test_unreadable_version_does_not_block_install(self):
        self.write(self.manifest, b'\xff')
        self.install()
        self.assertFalse((self.game/self.data_rel/'install_environment.json').exists())

    def test_ambiguous_manifest_drops_old_build_but_keeps_backup(self):
        self.install()
        rel=self.data_rel/'install_environment.json'
        old=(self.game/rel).read_bytes()
        self.write(self.manifest,b'"buildid" "26450656" "buildid" "99999999"')
        report=self.install()
        self.assertIsNone(json.loads((self.game/rel).read_text())['steam_build_id'])
        self.assertEqual((Path(report['backup'])/rel).read_bytes(),old)

    def test_repeat_install_does_not_reset_local_profiles_or_updater_history(self):
        first = self.install()
        profiles = self.game / self.data_rel / 'lesson_profiles.json'
        status = self.game / self.data_rel / 'update_status.json'
        self.write(profiles, b'{"user":"personal measured cases"}')
        self.write(status, b'{"phase":"error","downloaded_at":"previous download"}')
        second = self.install()
        self.assertEqual(second['initialized'], [])
        self.assertNotEqual(first['backup'], second['backup'])
        self.assertEqual(profiles.read_bytes(), b'{"user":"personal measured cases"}')
        self.assertEqual(status.read_bytes(), b'{"phase":"error","downloaded_at":"previous download"}')

    def test_missing_game_or_framework_fails_before_writing_runtime_or_defaults(self):
        (self.game / 'dinput8.dll').unlink()
        result = self.install(success=False)
        self.assertIn('compatible official REFramework', result.stderr)
        self.assertFalse((self.game / 'reframework').exists())
        self.assertFalse((self.home / '.local/state/sf6-training-coach').exists())


if __name__ == '__main__':
    unittest.main()
