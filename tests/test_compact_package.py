import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from tools.compact_package import REQUIRED, compact_package


ROOT = Path(__file__).resolve().parents[1]
ENTRY = 'reframework/autorun/FootworkCoach.lua'
DATA = 'reframework/data/FootworkCoach'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class CompactPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / 'build.zip'
        self.dest = self.base / 'compact'
        self.payloads = {name: b'public' for name in REQUIRED}
        for name in REQUIRED:
            if name.startswith('tools/'):
                self.payloads[name] = (ROOT / name).read_bytes()
        self.payloads.update({
            'README.md': '# Source\n\n## 训练场与录像操作\n使用 View。\n\n## 开发验证与打包\n开发专用。\n'.encode(),
            f'{DATA}/knowledge_pack.json': b'{"window":{"until":"2026-12-22"}}',
            'data/sources.lock.json': b'{"files":[{"local":"FAT/LICENSE"}]}',
            'data/vendor/sources.snapshot.json': b'{"files":[{"local":"FAT/LICENSE"}]}',
            'data/research/command-catalog-provenance.json': b'{}',
            'data/research/private-captures.json': b'{}',
            'data/vendor/FAT/frame-data.json': b'{}',
            'reframework/autorun/FootworkCoach/module.lua': b'-- module',
            'reframework/autorun/FootworkCoach/qa_native.lua': b'-- private test collector',
            f'{DATA}/native_moves/archived.json': b'private capture',
            'reframework/fonts/FootworkCoach-Inputs.ttf': b'font',
            'docs/数据同步.md': b'public guide',
            'tests/test_runtime.py': b'test source',
            'tools/collection_queue.py': b'research source',
            'prototype/lesson.html': b'prototype',
        })
        self.validation = {'runtime_version': '0.4.0-dev.2', 'release_status': 'development_candidate',
                           'acceptance_status': 'in_game_acceptance_pending', 'total_passed': 25}

    def build(self, tamper=None):
        manifest = {name: sha(raw) for name, raw in self.payloads.items()}
        with ZipFile(self.source, 'w') as archive:
            for name, raw in self.payloads.items():
                archive.writestr(name, b'tampered' if name == tamper else raw)
            archive.writestr('manifest.json', json.dumps(manifest))
            archive.writestr('validation.json', json.dumps(self.validation))

    def package(self):
        self.build()
        return compact_package(self.source, self.dest)

    def test_verified_install_archive_keeps_deps_and_provenance_and_omits_research(self):
        self.build()
        original = self.source.read_bytes()
        output = compact_package(self.source, self.dest)
        self.assertEqual(self.source.read_bytes(), original)
        with ZipFile(output) as archive:
            names = set(archive.namelist())
            self.assertTrue(REQUIRED <= names)
            self.assertIn('data/vendor/FAT/frame-data.json', names)
            self.assertIn('data/vendor/sources.snapshot.json', names)
            self.assertIn('data/research/command-catalog-provenance.json', names)
            self.assertIn('docs/数据同步.md', names)
            self.assertNotIn('data/research/private-captures.json', names)
            self.assertNotIn('tests/test_runtime.py', names)
            self.assertNotIn('tools/collection_queue.py', names)
            self.assertNotIn('prototype/lesson.html', names)
            self.assertNotIn('reframework/autorun/FootworkCoach/qa_native.lua', names)
            self.assertNotIn(f'{DATA}/native_moves/archived.json', names)
            self.assertEqual(archive.read(ENTRY), self.payloads[ENTRY])
            receipt = json.loads(archive.read('compaction.json'))
            self.assertEqual(receipt['source_sha256'], sha(original))
            manifest = json.loads(archive.read('manifest.json'))
            self.assertEqual(set(manifest) | {'manifest.json', 'validation.json'}, names)
            for name, checksum in manifest.items():
                self.assertEqual(sha(archive.read(name)), checksum)
            self.assertEqual(json.loads(archive.read('validation.json')), self.validation)
            self.assertIn('使用 View。', archive.read('README.md').decode())
            self.assertIn('--no-updater', archive.read('INSTALL.md').decode())
        with self.assertRaisesRegex(ValueError, 'directory must be new'):
            compact_package(self.source, self.dest)

    def test_stable_version_must_agree_with_lua_and_report(self):
        self.validation.update(runtime_version='1.0.0',release_status='stable',
                               acceptance_status='offline_verified_device_report_separate')
        key='reframework/autorun/FootworkCoach/lesson_runtime.lua'
        self.payloads[key]=b"local M={version='0.4.0-dev.2'}"
        with self.assertRaisesRegex(ValueError,'runtime or verification'):
            self.package()
        self.payloads[key]=b"local M={version='1.0.0'}"
        with ZipFile(self.package()) as z:
            self.assertNotIn('开发包',z.read('README.md').decode())
            self.assertNotIn('开发版',z.read('INSTALL.md').decode())

    def test_tampered_omitted_payload_is_detected_before_output(self):
        self.build(tamper='tests/test_runtime.py')
        with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
            compact_package(self.source, self.dest)
        self.assertFalse(self.dest.exists())

    def test_missing_installer_dependency_or_unsafe_path_is_rejected(self):
        removed = self.payloads.pop('tools/steamdeck_updater.py')
        self.build()
        with self.assertRaisesRegex(ValueError, 'missing install dependencies'):
            compact_package(self.source, self.dest)
        self.payloads['tools/steamdeck_updater.py'] = removed
        self.payloads['../escape'] = b'bad'
        self.build()
        with self.assertRaisesRegex(ValueError, 'unsafe ZIP path'):
            compact_package(self.source, self.dest)

    def test_missing_locked_vendor_file_is_rejected(self):
        self.payloads['data/vendor/sources.snapshot.json'] = b'{"files":[{"local":"FAT/missing.json"}]}'
        self.build()
        with self.assertRaisesRegex(ValueError, 'updater source missing'):
            compact_package(self.source, self.dest)

    def simulate(self, package, updater):
        setup = self.base / ('with-updater' if updater else 'offline')
        game = setup / 'Steam/steamapps/common/Street Fighter 6'
        support, home = setup / 'support', setup / 'home'
        bin_dir = setup / 'bin'
        for directory in (game, home, bin_dir):
            directory.mkdir(parents=True)
        (game / 'StreetFighter6.exe').write_bytes(b'SF6 mock')
        (game / 'dinput8.dll').write_bytes(b'REFramework mock')
        (game.parent.parent / 'appmanifest_1364780.acf').write_text('"buildid" "26450656"')
        packaged = setup / 'package'
        with ZipFile(package) as archive:
            archive.extractall(packaged)
        stub = bin_dir / 'systemctl'
        stub.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$SYSTEMCTL_LOG"\n')
        stub.chmod(0o700)
        log = setup / 'systemctl.log'
        env = dict(os.environ, HOME=str(home), PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
                   SYSTEMCTL_LOG=str(log), SF6_GAME_DIR=str(game), SF6_SUPPORT_DIR=str(support))
        command = [sys.executable, str(packaged / 'tools/install_steamdeck.py'), '--game-dir', str(game),
                   '--support-dir', str(support)] + ([] if updater else ['--no-updater'])

        def install():
            result = subprocess.run(command, env=env, capture_output=True, text=True, check=True, timeout=30)
            return json.loads(result.stdout)

        # The archive may have been changed after it was created.
        entry = packaged / ENTRY
        original = entry.read_bytes()
        entry.write_bytes(b'tampered')
        failed = subprocess.run(command, env=env, capture_output=True, timeout=30)
        self.assertNotEqual(failed.returncode, 0)
        self.assertFalse((game / 'reframework').exists())
        entry.write_bytes(original)
        extra = packaged / 'reframework/autorun/unexpected.lua'
        extra.write_bytes(b'extra')
        failed = subprocess.run(command, env=env, capture_output=True, timeout=30)
        self.assertNotEqual(failed.returncode, 0)
        self.assertFalse((game / 'reframework').exists())
        extra.unlink()
        first = install()
        self.assertEqual(first['updater'], updater)
        profile = game / DATA / 'lesson_profiles.json'
        private = b'{"local":"keep exactly"}'
        profile.write_bytes(private)
        (game / ENTRY).write_bytes(b'previous runtime')
        unrelated = game / 'reframework/autorun/OtherMod.lua'
        unrelated.write_bytes(b'other mod')
        if updater:
            self.assertEqual((support / 'tools/sync_data.py').read_bytes(), self.payloads['tools/sync_data.py'])
            self.assertTrue((support / 'data/vendor/FAT/LICENSE').is_file())
            self.assertTrue((support / 'licenses/SF6_Tools-LICENSE').is_file())
            self.assertTrue((support / 'licenses/LabMonsterCapture-LICENSE').is_file())
            history = support / '.data-sync/last-success.json'
            history.write_bytes(private)
            self.assertIn('--user restart sf6-coach-update.service', log.read_text())
        else:
            self.assertFalse(support.exists())
            self.assertFalse(log.exists())
        if updater:
            stub.write_text('''#!/bin/sh
case "$*" in
  *restart*)
    if [ ! -e "$SYSTEMCTL_LOG.failed" ]; then touch "$SYSTEMCTL_LOG.failed"; exit 9; fi
    touch "$SYSTEMCTL_LOG.restored" ;;
esac
''')
            failure = subprocess.run(command, env=env, capture_output=True, timeout=30)
            self.assertNotEqual(failure.returncode, 0)
            self.assertTrue(Path(str(log)+".restored").exists())
            self.assertEqual((game / ENTRY).read_bytes(), b'previous runtime')
            self.assertEqual(profile.read_bytes(), private)
            self.assertEqual(history.read_bytes(), private)
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$SYSTEMCTL_LOG"\n')
        second = install()
        self.assertEqual(second['initialized'], [])
        self.assertEqual((Path(second['backup']) / ENTRY).read_bytes(), b'previous runtime')
        self.assertEqual(profile.read_bytes(), private)
        if updater:
            self.assertEqual(history.read_bytes(), private)
        # Execute the exact uninstall instructions against this isolated fake game.
        guide = (packaged / 'INSTALL.md').read_text()
        script = guide.split('## 卸载', 1)[1].split('```sh\n', 1)[1].split('```', 1)[0]
        if updater:
            unrelated_support = support / 'my-private-file'
            unrelated_support.write_bytes(private)
            wrong = subprocess.run(command[:4]+['--support-dir',str(home),'--uninstall'], env=env, capture_output=True)
            self.assertNotEqual(wrong.returncode, 0)
            self.assertTrue((game / ENTRY).exists())
        other_font = game / 'reframework/fonts/FootworkCoach-unrelated.ttf'
        other_font.write_bytes(private)
        script = script.strip() + ' --game-dir "$SF6_GAME_DIR" --support-dir "$SF6_SUPPORT_DIR"'
        result = subprocess.run(['/bin/sh', '-c', script], cwd=packaged, env=env, capture_output=True,
                                text=True, check=True, timeout=30)
        archive = Path(result.stdout.strip().split('备份目录 ', 1)[1])
        self.assertEqual((archive / 'data/FootworkCoach/lesson_profiles.json').read_bytes(), private)
        self.assertFalse((game / ENTRY).exists())
        self.assertFalse((game / DATA).exists())
        self.assertEqual(unrelated.read_bytes(), b'other mod')
        self.assertEqual((game / 'dinput8.dll').read_bytes(), b'REFramework mock')
        self.assertEqual(other_font.read_bytes(), private)
        if updater:
            self.assertEqual(list(support.iterdir()), [unrelated_support])
            self.assertEqual(unrelated_support.read_bytes(), private)
            self.assertIn('--user disable --now sf6-coach-update.service', log.read_text())
            self.assertEqual((archive / 'support/.data-sync/last-success.json').read_bytes(), private)
            self.assertFalse((home / '.config/systemd/user/sf6-coach-update.service').exists())
        else:
            self.assertFalse(log.exists())

    def test_default_and_no_updater_install_upgrade_and_uninstall(self):
        package = self.package()
        self.simulate(package, True)
        self.simulate(package, False)


if __name__ == '__main__':
    unittest.main()
