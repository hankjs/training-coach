"""Local training command probes. A candidate is not proof of a specific variant."""
if __package__:
    from . import roster_commands,ingrid_extensions
else:
    import roster_commands,ingrid_extensions


def recipes():
    result={}
    def add(name,slot,target,command,tail=150):
        result[name]=dict(kind='special',slot=slot,name=name,target=target,command=command,tail=tail)

    def motion(seq,key):
        masks={'2':2,'3':6,'6':4,'1':10,'4':8}
        steps=[[masks[d],2] for d in seq]
        steps[-1][0]+=key
        return steps

    for seq,buttons,targets in (
        ('236','P',[900,902,904,906]),('236','K',[920,921,922,928]),
        ('623','P',[955,956,957,958]),('623','K',[980,981,982,985]),
        ('214','K',[1000,1001,1002,1005])):
        for strength,bit,target in zip('LMHO',[1,2,4,3],targets):
            add(seq+strength+buttons,2,target,motion(seq,bit*(16 if buttons=='P' else 128)))
    add('KK',2,680,[[384,2]])
    for j,key in enumerate([128,256,512]):
        add('run-'+str(key),2,681+j,[[384,2],[0,12],[key,2]])
        add('jinrai-'+str(key),2,924+j,motion('236',128)+[[0,15],[4+key,2]])
    for seq,key,target in [('214214',128,1200),('236236',128,1210),('236236',16,1215)]:
        add('ken-'+str(target),2,target,motion(seq,key),450)
    for key,target in [(144,715),(152,717)]:
        add('throw-'+str(target),2,target,[[4,43],[0,10],[key,2]],450)
    for key,target in [(32,904),(40,906),(36,944),(42,969),(34,986),(38,990),
                       (288,1200),(296,1217),(290,1287)]:
        add('ingrid-'+str(target),1,target,[[key,2]],450 if target>=1200 else 150)
    return result


def pending_roster(character):
    """Reuse identical legacy P2 Ken inputs without re-labelling their results."""
    character=int(character)
    prior={(tuple(map(tuple,t['command'])),t['tail']) for t in recipes().values()
           if character==10 and t['slot']==2}
    plans=roster_commands.recipes(character)
    plans.update(roster_commands.reference_recipes(character))
    return {k:t for k,t in plans.items() if (tuple(map(tuple,t['command'])),t['tail']) not in prior}


def validate(data):
    t=data['trial']
    frames=data['frames']
    a,b=frames[0]['players']
    roster_trial=t['name'].startswith(('roster-','reference-'))
    extension=t['name'].startswith('ingrid-ext-')
    if extension:
        spec=ingrid_extensions.recipes().get(t['name']) if b['character']==10 else None
    elif roster_trial:
        if (a.get('style'),b.get('style'))!=('modern','classic') or a['character']!=32:
            raise ValueError('wrong roster matchup')
        lookup=roster_commands.reference_recipes if t['name'].startswith('reference-') else roster_commands.recipes
        spec=lookup(b['character']).get(t['name'])
    else:
        spec=recipes().get(t['name']) if b['character']==10 else None
    if not spec or t.get('target')!=spec.get('target') or any(t.get(k)!=v for k,v in spec.items()) or t['wait'] not in (16,33):
        raise ValueError('unrecognized special trial')
    plan=[[0,t['wait']],*t['command'],[0,t['tail']]]
    masks=[0]+[k for k,n in plan for _ in range(n)]+[0]*3
    if (plan!=[[r['relative_mask'],r['frames']] for r in t['steps']]
            or len(masks)!=len(frames) or t['total']+4!=len(frames)
            or data['summary']['status']!='completed'
            or (a['x'],b['x'])!=(-1.5,1.5)):
        raise ValueError('incomplete special trial')
    slot=t['slot']
    for i,(s,mask) in enumerate(zip(frames,masks)):
        if (s['paused']!=(i==0) or s['players'][2-slot]['input_absolute']!=0
                or s['players'][slot-1]['input_relative']!=mask):
            raise ValueError(f'special input mismatch at {i}')
    press=next(i for i,k in enumerate(masks) if k>=16)
    targets=roster_commands.candidates(b['character'],t['name']) if roster_trial else (t['target'],)
    if extension:
        targets=ingrid_extensions.candidates(t['name'])
    # A hold split across bounded steps does not produce a second button press.
    final_press=max(i for i in range(1,len(masks)) if masks[i] & ~masks[i-1] & ~15)
    parent={'ingrid-ext-670-to-671':670,'ingrid-ext-674-to-675':674,
            'ingrid-ext-j9-655-to-656':655,'run-':680,'jinrai-':920}
    for prefix,source in parent.items():
        if t['name'].startswith(prefix) and not any(
                s['players'][slot-1]['action_id']==source for s in frames[press:final_press]):
            targets=()
    actual=next((i for i in range(final_press,len(frames))
                 if frames[i]['players'][slot-1]['action_id'] in targets
                 and frames[i-1]['players'][slot-1]['action_id']!=frames[i]['players'][slot-1]['action_id']),None)
    return slot,t['name'],press,t.get('target'),actual


def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS commands(
      capture INTEGER PRIMARY KEY REFERENCES captures ON DELETE CASCADE,
      slot INTEGER,recipe TEXT,button_idx INTEGER,expected_action INTEGER,observed_idx INTEGER);
    CREATE TABLE IF NOT EXISTS signals(
      capture INTEGER,idx INTEGER,side INTEGER,objects INTEGER,counter_dm_flag INTEGER,
      counter_fw_flag INTEGER,counter_trg INTEGER,trade_dm_flag INTEGER,sp_armor INTEGER,
      sp_armor_timer INTEGER,damage_type INTEGER,
      PRIMARY KEY(capture,idx,side),
      FOREIGN KEY(capture,idx,side) REFERENCES samples ON DELETE CASCADE) WITHOUT ROWID;
    """)


def record(db,cid,data):
    db.execute('INSERT INTO commands VALUES(?,?,?,?,?,?)',(cid,*validate(data)))
    keys='counter_dm_flag counter_fw_flag counter_trg trade_dm_flag sp_armor sp_armor_timer damage_type'.split()
    db.executemany('INSERT INTO signals VALUES(?,?,?,?,?,?,?,?,?,?,?)',(
        (cid,i,side,s['objects']['count'] if s['objects']['known'] else None,
         *((p.get('qa_flags') or {}).get(k) for k in keys))
        for i,s in enumerate(data['frames']) for side,p in enumerate(s['players'],1)))
