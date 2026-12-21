import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location('steamdeck_updater_tested', TOOLS / 'steamdeck_updater.py')
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


class UpdaterTests(unittest.TestCase):
    def test_process_discovery_excludes_launchers_and_uses_start_time(self):
        with tempfile.TemporaryDirectory() as temp:
            proc = Path(temp)
            for pid, command in [('10', b'S:\\steamapps\\StreetFighter6.exe\0'),
                                 ('11', b'python3\0proton\0StreetFighter6.exe\0')]:
                entry = proc / pid
                entry.mkdir()
                (entry / 'cmdline').write_bytes(command)
                (entry / 'stat').write_text(pid + ' (game thread) ' + ' '.join(['S'] + ['0'] * 18 + ['12345']))
            self.assertEqual(updater.game_sessions(proc, os.getuid()), {'10:12345'})

    def test_failed_update_preserves_runtime_pack_and_reports_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / 'game/reframework/data/FootworkCoach/knowledge_pack.json'
            output.parent.mkdir(parents=True)
            output.write_bytes(b'original')
            def fail(args):
                raise OSError('network unavailable')
            self.assertFalse(updater.refresh(root, root / 'game', root / 'state', 'test', execute=fail))
            self.assertEqual(output.read_bytes(), b'original')
            report = json.loads(output.with_name('update_status.json').read_text())
            self.assertEqual(report['phase'], 'error')
            self.assertTrue(report['cached_data_available'])

    def test_success_status_identifies_the_installed_generation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            def succeed(args):
                Path(args.output).write_bytes(b'new pack')
                return {'downloaded_at': 'now', 'previous_downloaded_at': 'before'}, {}
            self.assertTrue(updater.refresh(root, root / 'game', root / 'state', 'test', execute=succeed))
            path = root / 'game/reframework/data/FootworkCoach/update_status.json'
            report = json.loads(path.read_text())
            self.assertEqual(report['phase'], 'success')
            self.assertEqual(report['previous_downloaded_at'], 'before')
            self.assertEqual(len(report['generation']), 64)


if __name__ == '__main__':
    unittest.main()
