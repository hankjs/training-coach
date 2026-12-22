"""Exercise failures that must not leave part of a new runtime in the game."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from tools import install_steamdeck as installer


class RecoveryTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.game = self.root / 'game'
        self.package = self.root / 'package'
        self.home = self.root / 'home'
        self.game.mkdir()
        for name in ('dinput8.dll', 'StreetFighter6.exe'):
            (self.game / name).touch()
        self.entry = Path('reframework/autorun/FootworkCoach.lua')
        self.data = Path('reframework/data/FootworkCoach')
        for name in (self.entry, self.data / 'knowledge_pack.json'):
            path = self.package / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'{}')
        (self.game / self.entry).parent.mkdir(parents=True)
        (self.game / self.entry).write_bytes(b'old runtime')

    def run_install(self, *args):
        argv = ['install', '--game-dir', str(self.game)] + list(args or ('--no-updater',))
        with mock.patch.object(installer, 'ROOT', self.package), mock.patch('sys.argv', argv), \
             mock.patch.object(Path, 'home', return_value=self.home):
            installer.main()

    def test_interruption_during_initialization_restores_empty_files_and_runtime(self):
        (self.game / self.data).mkdir(parents=True)
        profile = self.game / self.data / 'lesson_profiles.json'
        profile.touch()
        original = installer.atomic_write

        def simulated_write(dest, payload):
            if dest.name == 'update_status.json':
                raise OSError('simulated disk full')
            original(dest, payload)

        with mock.patch.object(installer, 'atomic_write', side_effect=simulated_write):
            with self.assertRaisesRegex(OSError, 'disk full'):
                self.run_install()
        self.assertEqual((self.game / self.entry).read_bytes(), b'old runtime')
        self.assertEqual(profile.read_bytes(), b'')
        self.assertEqual(list(profile.parent.iterdir()), [profile])
        self.assertFalse(list(self.home.rglob('installed.json')))

    def test_link_inside_game_refused_before_writing(self):
        other = self.root / 'unrelated'
        other.mkdir()
        (self.game / 'reframework/data').symlink_to(other, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'symbolic link'):
            self.run_install()
        self.assertEqual(list(other.iterdir()), [])
        self.assertEqual((self.game / self.entry).read_bytes(), b'old runtime')

    def test_updater_refuses_preexisting_or_linked_state_before_writes(self):
        support = self.root / 'support'
        folder = support / '.data-sync'
        folder.mkdir(parents=True)
        unrelated = self.root / 'unrelated'
        unrelated.write_bytes(b'other')
        for name in installer.SYNC_FILES:
            for link in (True, False):
                with self.subTest(name=name, link=link), mock.patch.object(installer, 'systemctl') as service, \
                     mock.patch('sys.stderr'), mock.patch.object(installer, 'atomic_write') as write:
                    path = folder / name
                    if link:
                        path.symlink_to(unrelated)
                    else:
                        path.write_bytes(b'other')
                    with self.assertRaises(ValueError if link else SystemExit):
                        self.run_install('--support-dir', str(support))
                    service.assert_not_called()
                    write.assert_not_called()
                    self.assertEqual(path.read_bytes(), b'other')
                    path.unlink()

    def test_interrupted_after_replacement_or_unlink_restores_original(self):
        path = self.game / self.entry
        for payload in (b'new', None):
            changes = installer.Changes(self.home / 'backup')
            def interrupt(*args):
                if payload is None:
                    original_unlink(path)
                else:
                    path.write_bytes(payload)
                raise KeyboardInterrupt
            original_unlink = Path.unlink
            with mock.patch.object(Path, 'unlink', interrupt), mock.patch.object(installer, 'atomic_write', interrupt):
                with self.assertRaises(KeyboardInterrupt):
                    changes.apply(path, self.entry, payload)
            changes.rollback()
            self.assertEqual(path.read_bytes(), b'old runtime')

    def test_new_profile_during_install_preserved_and_omitted_from_receipt(self):
        profile = self.game / self.data / 'lesson_profiles.json'
        original = installer.atomic_write

        def create_profile(dest, payload):
            if dest == self.game / self.entry:
                profile.parent.mkdir(parents=True, exist_ok=True)
                profile.write_bytes(b'private')
            original(dest, payload)

        with mock.patch.object(installer, 'atomic_write', create_profile), mock.patch('sys.stdout'):
            self.run_install()
        self.assertEqual(profile.read_bytes(), b'private')
        self.assertNotIn(profile.name, next(self.home.rglob('installed.json')).read_text())

    def test_game_only_uninstall_does_not_require_a_service_path(self):
        self.game = self.game.rename(self.root / 'game$')
        with mock.patch('sys.stdout'), mock.patch.object(installer, 'systemctl') as service:
            self.run_install()
            self.run_install('--uninstall')
        service.assert_not_called()
        self.assertFalse((self.game / self.entry).exists())

    def test_read_only_entry_does_not_prevent_restarting_previous_service(self):
        support = self.root / 'support'
        unit = self.home / '.config/systemd/user/sf6-coach-update.service'
        unit.parent.mkdir(parents=True)
        unit.write_text(installer.unit_text(self.game, support))
        original = installer.atomic_write

        def deny_entry(dest, payload):
            if dest == self.game / self.entry:
                raise PermissionError('read only')
            original(dest, payload)

        with mock.patch.object(installer, 'service_state', return_value=(True, True)), \
             mock.patch.object(installer, 'support_sources', return_value=[]), \
             mock.patch.object(installer, 'atomic_write', deny_entry), \
             mock.patch.object(installer, 'systemctl') as service:
            with self.assertRaisesRegex(PermissionError, 'read only'):
                self.run_install('--support-dir', str(support))
        self.assertEqual(service.call_args_list, [mock.call('stop', unit.name), mock.call('daemon-reload'),
                                                  mock.call('enable', unit.name), mock.call('restart', unit.name)])
        self.assertEqual((self.game / self.entry).read_bytes(), b'old runtime')
