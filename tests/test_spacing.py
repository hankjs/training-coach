import unittest
from tools.compile_spacing import inspect


def trace():
    frames = []
    for i in range(35):
        def player(n):
            return dict(character=n, style='modern' if n==32 else 'classic', facing_right=n==32,
                        state_name='FOOTWORK', action_id=11 if n==32 else 1, action_frame=i, x=0 if n==32 else 1,
                        y=0, hp=10000, input_absolute=0, input_relative=0, hitstun=0, blockstun=0, hitstop=0,
                        boxes=dict(complete=True,errors=0,strike=[]))
        a,b=player(32),player(10)
        if i==1:
            a.update(input_relative=4,input_absolute=8)
        if i>=5:
            a.update(action_id=618,action_frame=i-5,x=.35)
            b['x']=1.05
        if i in (5,6):
            a.update(input_absolute=256,input_relative=256)
        if i>=13:
            a['boxes']['strike']=[{}]
        frames.append(dict(players=[a,b],frame=i,source_frame=i,round=1,segment_key='x',paused=i==0,
                           build_label='steam-build:26450656',battle_instance=1,recording_playing=False,
                           objects=dict(known=True,count=0),
                           context=dict(mode=2,training_verified=True,network_checked=True,network_battle=False)))
    return dict(frames=frames,trial=dict(walk=1,wait=3,mask=256))


class SpacingTest(unittest.TestCase):
    def test_only_confirmed_first_hit_permits_later_active_frames(self):
        data=trace()
        with self.assertRaisesRegex(ValueError,'missing active interval'):
            inspect(data)
        a,b=data['frames'][13]['players']
        b.update(hp=9600,hitstun=4)
        with self.assertRaisesRegex(ValueError,'ambiguous damage'):
            inspect(data)
        a['hitstop']=3
        _,sample=inspect(data)
        self.assertEqual(sample['contact'],9)
        self.assertAlmostEqual(sample['target_push_before_contact'],.05)

    def test_push_requires_tested_build_target_and_separation(self):
        for build,opponent,x in [('steam-build:1',10,1.05),('steam-build:26450656',11,1.05),
                                 ('steam-build:26450656',10,1.09)]:
            data=trace()
            for f in data['frames']:
                f['build_label']=build
                f['players'][1]['character']=opponent
            data['frames'][5]['players'][1]['x']=x
            with self.assertRaisesRegex(ValueError,'unexplained target displacement'):
                inspect(data)

    def test_zero_stun_reaction_needs_matching_damage_action_and_hitstop(self):
        data=trace()
        data['trial']['mask']=264
        for f in data['frames'][5:]:
            p=f['players'][0]
            p['action_id']=674
            if p['input_relative']:
                p.update(input_relative=264,input_absolute=260)
        a,b=data['frames'][13]['players']
        a['hitstop']=12
        b.update(hp=9200,action_id=244,state_name='DAMAGE',hitstop=13)
        self.assertEqual(inspect(data)[1]['reaction']['hitstun'],0)
        for field,value in [('hitstop',0),('state_name','FOOTWORK'),('hp',9100),('action_id',252)]:
            old=b[field]
            b[field]=value
            with self.assertRaisesRegex(ValueError,'ambiguous damage'):
                inspect(data)
            b[field]=old


class BracketTest(unittest.TestCase):
    def samples(self,distance,contact,n=3):
        return [dict(distance=distance,contact=contact,source=1,instance=2,frame=3,
                     segment=i,sha256=str(i)) for i in range(n)]

    def test_far_hits_alone_and_duplicate_misses_do_not_define_a_boundary(self):
        from tools.spacing_bounds import bracket
        hits=self.samples(1,5)
        self.assertEqual(bracket(hits+self.samples(2,None,1)*3)['status'],'need_miss')
        self.assertEqual(bracket(hits+self.samples(2,None))['gap'],1)
        self.assertEqual(bracket(hits+self.samples(.9,None,1))['status'],'conflict')

    def test_crouch_requires_down_and_its_own_action(self):
        data=trace()
        for f in data['frames']:
            f['players'][1].update(action_id=4,state_name='SIT',input_relative=2,input_absolute=2)
        a,b=data['frames'][13]['players']
        a['hitstop']=4
        b.update(hp=9500,hitstun=4)
        self.assertEqual(inspect(data)[0][3],4)
        data['frames'][10]['players'][1]['input_relative']=0
        with self.assertRaisesRegex(ValueError,'input mismatch'):
            inspect(data)


class HitEffectTest(unittest.TestCase):
    def test_same_command_separate_damage_and_timing_bands(self):
        from tools.compile_spacing import derive
        binding=('steam-build:1',10,11,1,618,256,'强')
        curriculum={'characters':{'ingrid':{'action_links':{'618':{'moves':['test']}},
                     'moves':[dict(id='test',modern_routes=['强'])]}}}
        rows=[]
        for d in range(1,8):
            events=[]
            if d<7:
                events.append(dict(elapsed=9 if d<=3 else 15,damage=400,target_action=1,
                                   hitstun=4,hitstop=3,own_hitstop=3))
                if d<=3:
                    events.append(dict(events[0],elapsed=22))
            for n in range(3):
                rows.append(dict(instance=1,frame=n,segment=d,source=1,distance=d,epoch=1,
                                 sha256=str(len(rows)),events=events,contact=events[0]['elapsed'] if events else None))
        variants=derive(binding,rows,curriculum)
        self.assertEqual([(p['distance_min'],p['distance_max'],p['observed_hits'],p['startup_frames']) for p in variants],
                         [(1,3,[400,400],9),(4,6,[400],15)])
        rows[-1]['contact']=15
        with self.assertRaisesRegex(ValueError,'inconsistent contact'):
            derive(binding,rows,curriculum)

    def test_prediction_disagreement_retains_pose_and_distance(self):
        from tools.compile_spacing import projection_warnings
        model=dict(build='A',action=618,sweep=[(15,[(0,2,0,2)])])
        row=dict(distance=2.1,hurt=[(1.9,2.3,.5,1.5)],contact=16)
        self.assertEqual(projection_warnings(model,{('A',10,11,4,618,256,'强'):[row]}),[[10,4,2.1]])

    def test_transition_plan_requires_consistent_independent_endpoints(self):
        from tools.spacing_bounds import effect_changes
        def point(d, damage, frames=35):
            event=dict(elapsed=5,damage=damage,target_action=208,hitstun=17,hitstop=9,own_hitstop=9)
            return dict(build='A',opponent=10,own=11,target_action=4,move=618,command='强',
                        distance=d,frames=frames,events=[event] if damage else [],
                        sources=[f'{d}-{damage}-{i}' for i in range(3)])
        a,b,c=point(1,800),point(2,400),point(2.047,0)
        changes,plan=effect_changes([c,a,b])
        self.assertEqual([r['kind'] for r in changes],['effect','contact'])
        self.assertEqual([(r['reason'],r['distance']) for r in plan],[('damage',1.5)])
        self.assertEqual(effect_changes([a,b,point(2,800),c])[0],[])
        self.assertEqual(effect_changes([a,dict(b,sources=['x']*3),c])[0],[])
        self.assertEqual(effect_changes([a,dict(b,frames=10)])[1][0]['reason'],'match_capture_length')
        self.assertEqual(effect_changes([a,dict(b,own=1)]),([],[]))

    def test_stationary_projection_keeps_holes_and_later_strikes(self):
        from tools.distance_plan import changes
        self.assertIsNone(changes([(1,[]),(2,None)]))
        self.assertEqual(changes([(1,[])]),[])
        result=changes([(15,[[0,2],[3,4]]),(9,[[0,1]]),(16,[[0,1.5]])])
        self.assertEqual([r['distance'] for r in result],[1,1.5,2,3,4])
        self.assertEqual([r['reason'] for r in result],['timing','later_overlap','contact','contact','contact'])
        self.assertEqual(result[0]['near'],[9,15,16])
        self.assertEqual(result[0]['far'],[15,16])

    def test_overlap_does_not_imply_damage(self):
        from tools.contact_audit import inspect
        def actor(lo,side):
            box=dict(left=lo,right=lo+1,bottom=0,top=2)
            return dict(action_id=1,action_frame=0,hp=10000,boxes={'complete':True,side:[box]})
        a,b=actor(0,'strike'),actor(.9,'hurt')
        rows=[dict(players=[a,b],source_frame=i) for i in range(3)]
        sample=inspect(dict(trial=dict(walk=1,wait=0),frames=rows))[0]
        self.assertAlmostEqual(sample['intersections'][0]['width'],.1)
        self.assertEqual(sample['hp_loss'],0)
        b['boxes']['complete']=False
        self.assertIsNone(inspect(dict(trial=dict(walk=1,wait=0),frames=rows))[0]['intersections'])

    def test_reference_tags_without_a_native_link_are_still_indexed(self):
        from tools.effect_references import rows
        effects=dict(reference={'618':[dict(key='A')]},fat=dict(revision='v'),
                     source_moves={'A':[dict(extraInfo=['Only the second hit is cancelable'],active='5(1)3')],
                                   'B':[dict(extraInfo=['Cannot hit crouching opponents'])]})
        a,b=list(rows(effects))
        self.assertEqual(a[1],'618')
        self.assertIn('有效帧间隔',a[4]);self.assertIn('分段',a[4])
        self.assertEqual(b[1],'');self.assertIn('站蹲差异',b[4])

    def test_reference_scope_and_ambiguous_actions_are_local_to_fighter(self):
        from tools.effect_references import roster_table
        import csv,io
        chars={name:dict(name=name,moves=[dict(id=1,key='HK')],
                         action_links={str(code):dict(moves=[1])})
               for name,code in [('A',618),('B',620),('C',621)]}
        knowledge=dict(curriculum=dict(characters=chars),sources=dict(fat=dict(revision='rev')),
                       moves=[dict(character=n,key='HK',raw=dict(dmg=d)) for n,d in
                              [('A','800 (400x2)'),('B','900~1000'),('C',500)]])
        roster=dict(build='test',characters={'1':dict(name='A'),'2':dict(name='B'),'common':{}})
        lines=roster_table(knowledge,roster).decode('utf-8-sig')
        a,b=csv.DictReader(io.StringIO(lines))
        self.assertEqual((a['关联动作'],b['关联动作']),('618','620'))
        self.assertIn('分段',a['待核对条件（关键词）'])
        self.assertIn('伤害区间',b['待核对条件（关键词）'])

    def test_effect_coverage_does_not_count_unmeasured_crouch_as_miss(self):
        import csv,io
        from tools.effect_coverage import summary
        roster=dict(build='A',characters={'common':{},'1':dict(name='ryu')})
        pack=dict(reach=[dict(action=618,command='强')])
        bounds=dict(rows=[dict(opponent=1,move=618,target=1,own=11,command='强',
                               points=[dict(sources=['x','y','z'])],hit=None,miss=3,gap=None,
                               profile=None,status='need_hit')])
        data=summary(roster,pack,bounds,dict(transitions=[],observations=[]))
        rows=list(csv.reader(io.StringIO(data.decode('utf-8-sig'))))
        self.assertEqual(len(rows),3)
        self.assertEqual([r[-2] for r in rows[1:]],['need_hit','untested'])
        self.assertEqual(rows[2][10],'')
