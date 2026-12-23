import unittest
from tools.motion_index import normal_blocks
from tools.normal_audit import inspect
from tools.hurt_audit import compare


class NormalAuditTests(unittest.TestCase):
    def test_stance_changes_mask_and_timing(self):
        self.assertEqual(normal_blocks('stand',256),[('拉开距离',[(8,120),(0,20)]),('MK',[(256,2),(0,70)])])
        self.assertEqual(normal_blocks('stand')[1],('LP',[(16,2),(0,70)]))
        self.assertEqual(normal_blocks('crouch')[-1],('2+HK',[(2,7),(514,2),(0,63)]))
        self.assertEqual(normal_blocks('jump')[1][1][2],(16,2))
        with self.assertRaises(ValueError):
            normal_blocks('unknown')

    def test_action_and_actual_boxes_required(self):
        row=dict(input_relative=16,action=600,action_frame=0,step_frame=0,state='ATCK',strike_local='[]',
                 hurt=2,strike=1,contact=False)
        active=dict(row,action_frame=1,step_frame=1,strike_local='[[1,2,0,1,3]]',strike=3)
        end=dict(row,action=1,input_relative=0,state='FOOTWORK',step_frame=2)
        def status(change):
            return inspect([row,dict(active,**change),end],'LP',{'600':dict(classic='LP')})[-1]
        self.assertEqual(status({}),'已观测')
        idle=dict(end,action=600,action_frame=2)
        summary=inspect([row,active,idle],'LP',{'600':dict(classic='LP')})
        self.assertEqual((summary[2],summary[-1]),(2,'已观测'))
        split=inspect([row,dict(active,action=601,action_frame=0),end],'LP',{'600':dict(classic='LP')})
        self.assertEqual(split[-2:],['600(0-0)/601(0-0)','已观测'])
        self.assertEqual(status(dict(hurt=None)),'缺框数据')
        self.assertEqual(status(dict(contact=True)),'发生接触')
        self.assertEqual(status(dict(action_frame=2)),'动作帧不连续')
        self.assertEqual(status(dict(strike_local='[]')),'未读到攻击框')

    def test_no_inference_outside_source_interval(self):
        shape=((1,2,3,4),)
        spans=[(0,4,shape),(4,6,None)]
        self.assertEqual(compare(3,shape,spans),'same')
        self.assertEqual(compare(4,shape,spans),'unknown_native')
        self.assertEqual(compare(6,shape,spans),'outside')
        self.assertEqual(compare(3,(),spans),'empty_live')
        self.assertEqual(compare(3,None,spans),'unknown_live')
