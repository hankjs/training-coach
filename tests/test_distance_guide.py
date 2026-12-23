import unittest

from tools.distance_guide import render


class GuideTests(unittest.TestCase):
    def test_points_are_ordered_escaped_and_not_interpolated(self):
        roster=dict(build='b',characters={'10':dict(name='ken <test>')})
        row=dict(command='强',opponent=10,move=618,own=11,target_action=4,sources=['a','b','c'])
        event=dict(damage=400,elapsed=13,active_frame=12,target_action=214,hitstun=23,own_hitstop=7,hitstop=7)
        effects=dict(reference={},observations=[dict(row,distance=2.1,events=[]),
            dict(row,distance=1.8,events=[event,event]),dict(row,distance=2,events=[event])])
        doc=render(roster,effects).decode()
        self.assertIn('ken &lt;test&gt;',doc)
        self.assertIn('400+400',doc)
        self.assertEqual(doc.count('data-opponent="10"'),3)
        self.assertLess(doc.index('1.8000'),doc.index('2.0000'))
        self.assertLess(doc.index('2.0000'),doc.index('2.1000'))

    def test_stance_exclusion_requires_unanimous_explicit_reference(self):
        from tools.distance_guide import excludes_crouch
        a=dict(source=dict(extraInfo=['Cannot hit crouching opponents.']))
        b=dict(source=dict(extraInfo=['Cannot hit crouching opponents after a jump']))
        self.assertTrue(excludes_crouch([a]))
        self.assertFalse(excludes_crouch([]))
        self.assertFalse(excludes_crouch([a,b]))

    def test_filter_marks_both_endpoints_and_shared_sample(self):
        roster=dict(build='b',characters={'10':dict(name='ken')})
        row=dict(command='强',opponent=10,move=618,own=11,target_action=4,events=[])
        effects=dict(reference={},observations=[dict(row,distance=i,sources=[s]) for i,s in enumerate('abc')],
                     transitions=[dict(kind='effect',changed=['damage'],samples_a=['a'],samples_b=['b']),
                                  dict(kind='contact',changed=['damage'],samples_a=['b'],samples_b=['c'])])
        doc=render(roster,effects).decode()
        for label in ('damage','contact damage','contact'):
            self.assertIn('data-change="'+label+'"',doc)

    def test_library_keeps_unlinked_moves_and_escapes_notes(self):
        from tools.distance_guide import library
        from tools.effect_references import COLUMNS
        import csv
        import io
        buf=io.StringIO()
        writer=csv.DictWriter(buf,fieldnames=['角色','招式',*COLUMNS])
        writer.writeheader()
        writer.writerow({'角色':'Ingrid','招式':'Stand HK','待核对条件（关键词）':'分段、取消说明',
                         '来源备注摘录':'<script>abc</script>'})
        doc=library(buf.getvalue().encode('utf-8-sig'))
        self.assertIn('Stand HK',doc)
        self.assertIn('<option>分段</option>',doc)
        self.assertNotIn('<script>',doc)
        self.assertIn('&lt;script&gt;',doc)

    def test_impact_keeps_short_inconclusive_capture(self):
        from tools.distance_guide import impacts
        r=dict(distance=4.32,own=3,own_losses=[],events=[],frames=124,outcome='未确认')
        doc=impacts(dict(trials=[r,dict(r,frames=224,outcome='双方挥空')]))
        self.assertEqual(doc.count('4.3200'),2)
        self.assertIn('<td>双方挥空</td>',doc)
        self.assertIn('<td>未确认</td>',doc)
