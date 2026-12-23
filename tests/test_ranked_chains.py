import unittest

from tools.compile_ranked_chains import binding, base_cap, modern_motion
from tools.compile_punish_windows import window


class RankedChains(unittest.TestCase):
    def test_meter_and_notation_agree(self):
        for command in ('[4]6+HP', '236+P', 'j.214+MK', '214+MK (hold)', '> LP', '236+PP'):
            self.assertIsNone(binding({'classic':command}, 'classic', 0, 0))
        self.assertEqual(binding({'classic':'236+PP'}, 'classic', 20000, 0), ('236PP',0))
        self.assertEqual(binding({'classic':'236236+K'},'classic',0,10000),('236236K',0))
        self.assertIsNone(binding({'classic':'236+HP','modern':'> 弱'},'modern',0,0))
        self.assertIsNone(binding({'classic':'236+HP','modern':'AUTO + SP'},'modern',0,0))

    def test_manual_modern_motion_must_be_unique(self):
        a=dict(numCmd='236LP',ezCmd='qcf+L',moveType='special')
        b=dict(numCmd='236LK',ezCmd='qcf+L',moveType='special')
        self.assertEqual(modern_motion([a],'236LP'),('236L',16))
        self.assertIsNone(modern_motion([a,b],'236LP'))
        self.assertIsNone(modern_motion([b],'236LP'))
        self.assertIsNone(modern_motion([a],'236PP'))

    def test_no_upgrade_to_enhanced_damage(self):
        a=dict(numCmd='236HK',moveType='special',dmg=1000)
        b=dict(a,dmg='1200 (400x3)')
        self.assertEqual(base_cap([a,b],'236HK',0),1000)
        self.assertIsNone(base_cap([a,b],'236HK',10000))
        self.assertIsNone(base_cap([dict(a,dmg='1000~1200')],'236HK',0))

    def test_official_windows(self):
        row=dict(ID='10',官网对应='ok',操作='classic',官网启动='8',官网有效='8-10',
                 官网收招='*24',官网防御帧差='-10',出招动作号='637')
        self.assertEqual(window(row),((10,'classic',637),(10,34,10)))
        for key in ('官网对应','官网有效','官网启动','官网收招','官网防御帧差','出招动作号'):
            self.assertIsNone(window({**row,key:'unknown'}))
