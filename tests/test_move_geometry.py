import unittest

from tools.check_move_geometry import check


class GeometryTest(unittest.TestCase):
    def setUp(self):
        players = [dict(character=32, style='modern'), dict(character=10, style='classic')]
        identity = dict(build_label='steam-build:123', battle_instance=123)
        common = dict(**identity, schema='footwork.move_geometry.v1', complete=True, errors=[],
                      fab_style_id=0, players=players, native_capture_observed=True,
                      evidence_level='reference', selected_count=1)
        rect = dict(rect_id=1, OffsetX=60, OffsetY=50, SizeX=10, SizeY=20)
        fields = dict(Condition=0, RootOffset=dict(X=-10, Y=0))
        attack = dict(type='AttackCollisionKey', start_frame=1, end_frame=2,
                      fields_raw=dict(**fields, CollisionType=0, BoxList=[1], AttackDataListIndex=0))
        hurt = dict(type='DamageCollisionKey', start_frame=0, end_frame=10,
                    fields_raw=dict(**fields, CollisionType=0, Immune=0, TypeFlag=3,
                                    BodyList=[1], LegList=None, HeadList=None))
        self.own = dict(**common, side=1, rects=[dict(rect, rect_list_id=0)],
                        actions=[dict(action_id=612, keys=[attack])])
        self.target = dict(**common, side=2, rects=[dict(rect, rect_list_id=8)],
                           actions=[dict(action_id=1, keys=[hurt])])
        self.trace = []
        for i in range(4):
            ctx = dict(mode=2, training_verified=True, network_checked=True, network_battle=False)
            box = dict(complete=True, errors=0)
            p = dict(**players[0], x=0, y=0, facing_right=True, input_absolute=16 if i else 0,
                     action_id=612 if i else 1, action_frame=max(0,i-1),
                     boxes=dict(box, strike=[dict(left=.4,right=.6,bottom=.3,top=.7)] if i==2 else None))
            q = dict(**players[1], x=2, y=0, facing_right=False, input_absolute=0,
                     action_id=1, action_frame=i, hp=10000,
                     boxes=dict(box, hurt=[dict(left=1.4,right=1.6,bottom=.3,top=.7)]))
            self.trace.append(dict(**identity, context=ctx, source_frame=i, paused=False, players=[p,q]))

    def test_facing_root_offset_and_half_open_frames(self):
        result = check(self.own, self.target, self.trace)
        self.assertEqual(result['active'], [1])
        self.assertFalse(result['counter_verified'])

    def test_gap(self):
        self.trace[2]['source_frame'] += 1
        with self.assertRaisesRegex(ValueError, 'discontinuity'):
            check(self.own, self.target, self.trace)

    def test_wrong_box(self):
        self.own['rects'][0]['SizeX'] = 11
        with self.assertRaisesRegex(ValueError, 'strike mismatch'):
            check(self.own, self.target, self.trace)

    def test_truncated(self):
        with self.assertRaisesRegex(ValueError, 'incomplete strike'):
            check(self.own, self.target, self.trace[:-1])

    def test_other_damage_keys_do_not_appear_in_runtime_hurt_comparison(self):
        keys = self.target['actions'][0]['keys']
        for kind in (1, 2):
            fields = dict(keys[0]['fields_raw'], CollisionType=kind, BodyList=[2], Condition=7)
            keys.append(dict(type='DamageCollisionKey', fields_raw=fields, start_frame=0, end_frame=10))
        self.target['rects'].append(dict(self.target['rects'][0], rect_id=2, OffsetX=400))
        self.assertEqual(check(self.own, self.target, self.trace)['active'], [1])
        del keys[0]
        with self.assertRaisesRegex(ValueError, 'missing idle hurt'):
            check(self.own, self.target, self.trace)

    def test_unknown_damage_type_cannot_pass_runtime_hurt_comparison(self):
        keys = self.target['actions'][0]['keys']
        for collision_type in (None, 99):
            with self.subTest(collision_type=collision_type):
                fields = dict(keys[0]['fields_raw'])
                if collision_type is None:
                    del fields['CollisionType']
                else:
                    fields['CollisionType'] = collision_type
                keys[1:] = [dict(type='DamageCollisionKey', fields_raw=fields, start_frame=0, end_frame=10)]
                with self.assertRaisesRegex(ValueError, 'unknown damage collision type'):
                    check(self.own, self.target, self.trace)
