"""Run the Lua observer-route compiler against the actual pinned offline pack."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def lua(value):
    if value is None:
        return 'nil'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        # LuaJIT has no JSON \u escape. Keep UTF-8 and encode controls in Lua's
        # fixed-width decimal form so source notes remain literal data.
        escaped = ''.join('\\' + c if c in '\\"' else f'\\{ord(c):03d}' if ord(c) < 32 else c for c in value)
        return '"' + escaped + '"'
    if isinstance(value, list):
        return '{' + ','.join(lua(v) for v in value) + '}'
    return '{' + ','.join('[' + lua(k) + ']=' + lua(v) for k, v in value.items()) + '}'


class RealRouteTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('luajit'), 'LuaJIT is required for cross-language route validation')
    def test_ingrid_source_paths_match_remaining_actions_without_timing_or_input_authority(self):
        pack = json.loads((ROOT / 'reframework/data/FootworkCoach/knowledge_pack.json').read_text())
        subset = {key: pack[key] for key in ('runtime_verified', 'commands', 'routes')}
        script = """
package.path='./reframework/autorun/?.lua;'..package.path
local Routes=require('FootworkCoach/lesson_routes')
local r=Routes.new(dofile(arg[1]))
assert(r.parsed>0 and r.rejected>0)
local found=false
for _,o in ipairs(r:options(32,'classic',622))do
 if #o.steps==3 and o.steps[1].actions['635'] and o.steps[2].actions['622'] and o.steps[3].actions['945']then
  found=true
  assert(o.source_input=='cr. lp, cr. lk, cr. lp xx qcf+mk')
  assert(o.runtime_verified==false and o.executable==false and o.timing_known==false)
  assert(o.plan==nil and o.followup==nil)
 end
end
assert(found,'Pinned Ingrid low-light confirm route must be observable')
local modern=r:options(32,'modern',624)
assert(#modern>0,'Pinned modern crouch-light route has direct source display')
for _,o in ipairs(modern)do assert(o.plan==nil and o.executable==false)end
print('actual source routes '..r.parsed..'; retained original-only '..r.rejected)
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture, check = Path(temp) / 'fixture.lua', Path(temp) / 'check.lua'
            fixture.write_text('return ' + lua(subset))
            check.write_text(script)
            result = subprocess.run(['luajit', str(check), str(fixture)], cwd=ROOT,
                                    capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('actual source routes ', result.stdout)


if __name__ == '__main__':
    unittest.main()
