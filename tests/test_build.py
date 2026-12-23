"""Generic packages must not inherit local game evidence or QA artifacts."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from build import release_inputs


class ReleasePrivacyTests(unittest.TestCase):
    def inventory(self, files):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name, value in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(value) if isinstance(value, dict) else value)
            return {str(path.relative_to(root)) for path in release_inputs(root)}

    def test_machine_local_configuration_and_evidence_are_excluded_by_filename(self):
        files = {f'reframework/data/FootworkCoach/{name}': '{}' for name in (
            'lesson_config.json', 'lesson_profiles.json', 'install_environment.json',
            'lesson_observations.json', 'user_config.json', 'last_session.json',
            'input_calibration.json', 'update_status.json')}
        files['README.md'] = 'public documentation'
        self.assertEqual(self.inventory(files), {'README.md'})

    def test_renaming_private_evidence_does_not_bypass_schema_filter(self):
        files = {f'data/{index}.json': {'schema': schema} for index, schema in enumerate((
            'footwork-coach.lesson-profiles.v1', 'footwork-coach.install-environment.v1',
            'footwork-coach.observations.v1', 'footwork-coach.lesson-observations.v1',
            'footwork-coach.session.v2', 'footwork-coach.qa-acceptance.v1',
            'footwork-coach.input-calibration.v1', 'footwork-coach.input-mapping.v1',
            'footwork.move_geometry.v1'))}
        files['data/trial.json'] = dict(frames=[], trial={}, summary={})
        files['data/review.json'] = {'kind': 'sfstats-replay-review'}
        files['data/source.json'] = {'schema': 'footwork-coach.source-audit.v1'}
        self.assertEqual(self.inventory(files), {'data/source.json'})

    def test_temporary_qa_and_logs_are_excluded_without_excluding_tests(self):
        files = {name: 'temporary' for name in (
            'reframework/autorun/AAA_FootworkCoachQA.lua', 'data/qa-command.json',
            'data/qa_acceptance.json', 'notes/evidence.sqlite3', 'data/measure-test.json', 'coach-evidence/archive.json', '.work/probe.lua', 'qa/trace.json', 'docs/handoff/SESSION_HANDOFF.md',
            'sessions/session-12.json', 'logs/reframework.log', 'data/lesson.previous.json',
            'reframework/data/FootworkCoach/native_moves/native-dump.json')}
        files['tests/lesson_runtime_spec.lua'] = 'public regression test'
        self.assertEqual(self.inventory(files), {'tests/lesson_runtime_spec.lua'})

    def test_rebuild_filters_previous_metadata_but_keeps_dev_helpers(self):
        helpers={'tools/qa/AAATrainingCapture.lua','tools/qa/qa_native_frames.lua'}
        files={name:'{}' for name in helpers|{'tools/qa/other.lua','manifest.json','validation.json'}}
        self.assertEqual(self.inventory(files),helpers)

    def test_non_string_public_schema_is_not_a_private_schema(self):
        self.assertEqual(self.inventory({'data/public.json': {'schema': {'version': 1}}}), {'data/public.json'})


if __name__ == '__main__':
    unittest.main()
