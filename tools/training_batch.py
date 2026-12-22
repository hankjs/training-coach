"""Run a resumable offline training roster. No device access without an explicit action."""
import argparse
import gzip
import json
import time
from pathlib import Path

from . import training_capture as capture
from .archive_io import digest, encode, save
from .cpu_match_audit import require
from .training_deck import Deck
from .training_export import check_baseline, compare, export, inspect

DEFAULT = Path(__file__).with_name('training_roster.json')


def schedule(config, build, only=None, styles=None, masks=None, routes=None, inputs=None):
    chars = config['characters']
    grid = {c['id']: c['cell'] for c in chars}
    require(len(grid)==len(chars) and config['opponent'] in grid, 'duplicate ID or unknown opponent')
    require(all(type(k) is int and 1<=k<=255 and isinstance(v,list) and len(v)==2
                and all(type(n) is int and n>=0 for n in v) for k,v in grid.items()),'invalid roster grid')
    require(len(set(map(tuple,grid.values())))==len(grid),'duplicate roster cell')
    require(not only or set(only)<=grid.keys(),'unknown character filter')
    jobs = []
    for char in chars:
        if only and char['id'] not in only:
            continue
        for style in styles or config['styles']:
            keys = masks or char.get('masks',{}).get(style)
            args = dict(character=char['id'],style=style,slot=1,opponent=config['opponent'],
                        opponent_style='classic',build=build,tail=char.get('tail',config['tail']),masks=keys)
            if routes is not None:
                require(masks is None,'cannot combine masks with official routes')
                available={r['label']:r for r in routes if r['character']==char['id'] and r['style']==style}
                require(available and (not inputs or set(inputs)<=available.keys()),
                        f"missing official inputs for {char['id']} {style}")
                groups={}
                for label in inputs or available:
                    long=any(ref['category']=='Super Arts' for ref in available[label]['sources'])
                    groups.setdefault(600 if long else args['tail'],[]).append(label)
                for tail,labels in groups.items():
                    group=dict(args,routes=labels,masks=None,tail=tail)
                    jobs.append((group,capture.plan(**group)))
            else:
                jobs.append((args,capture.plan(**args)))
    require(jobs and len({(a['character'],a['style'],a['tail']) for a,_ in jobs})==len(jobs),'empty or duplicate plan')
    return grid,jobs


def verified(report, recipe):
    require(report['build']==recipe['build'] and report['pair']==recipe['pair'] and report['slot']==1,
            'receipt identity changed')
    require(len(report['rows'])==len(recipe['trials']),'trial count changed')
    for row,t in zip(report['rows'],recipe['trials']):
        path = Path(row['file'])
        raw = gzip.decompress(path.read_bytes())
        require(digest(raw)==row['sha256'] and row['mask']==t['command'][-2][0] and row.get('route')==t.get('route'),f'raw capture changed: {path}')
        capture.validate_original(json.loads(raw),t,recipe)
        inspect(raw,path)
    return [Path(row['file']) for row in report['rows']]


def wait_loaded(probe, build, pair, *, timeout=40):
    """After a confirmed selection, send no more keys until native training is ready."""
    deadline = time.monotonic()+timeout
    transient = {'offline training probe failed','native training menu/restore busy',
                 'training is paused, busy or physical input is held',
                 'fighters are not in neutral grounded state','input interface is unavailable or busy',
                 'probe fighter/build/battle identity missing','unknown native character or style'}
    while True:
        try:
            return probe(build,pair)
        except ValueError as exc:
            if str(exc) not in transient or time.monotonic()>=deadline:
                raise
            time.sleep(.12)


def execute(config, grid, jobs, output, deck, transport, menu, *, restore_build=None):
    batch_build=jobs[0][0]['build'] if jobs else restore_build
    refs = Path(config['refs'])
    require(refs.is_dir(),f'missing menu references: {refs}')
    output.mkdir(exist_ok=True,parents=True)
    deck.shots = output/'screens'
    deck.shots.mkdir(exist_ok=True)
    def probe(build, pair=None):
        deck.check()
        p = capture.probe_current(transport,output,build=build)
        capture._ready(p['result'],dict(build=build,pair=pair or p['pair']),centered=False)
        require(p['pair'][0] in grid and p['pair'][2:]==[config['opponent'],'classic'],
                'start in offline training with the configured 2P classic opponent')
        return p
    progress = output/'progress.json'
    results = []
    recovery = output/'restore-pending.json'
    original = None
    if recovery.exists():
        record = json.loads(recovery.read_bytes())
        pair = record['pair']
        require(record['build']==batch_build and record['host']==config['host']
                and pair[0] in grid and pair[1] in capture.MASKS and pair[2:]==[config['opponent'],'classic']
                and type(record['guard']) is bool, 'invalid or incompatible pending menu recovery')
        original = (pair,record['guard'])
    for i,(args,recipe) in enumerate(jobs,1):
        key = digest(encode(recipe).encode())
        marker = output/(key+'.json')
        state = dict(index=i,total=len(jobs),character=args['character'],style=args['style'],build=args['build'])
        try:
            save(progress,encode(dict(state,status='checking')).encode())
            if marker.exists():
                paths = verified(json.loads(marker.read_bytes()),recipe)
                status = 'verified'
            else:
                current = probe(args['build'])['pair']
                if original is None:
                    original = (current,menu.read_guard(deck,refs))
                    probe(args['build'],current)
                    require(type(original[1]) is bool, 'unrecognized original guard setting')
                    save(recovery,encode(dict(pair=current,build=args['build'],host=config['host'],
                                              guard=original[1])).encode(),immutable=True)
                if current != recipe['pair']:
                    menu.change(deck,current[0],args['character'],args['style'],grid,refs,opponent=args['opponent'])
                    wait_loaded(probe,args['build'],recipe['pair'])
                menu.clear_guard(deck,refs)
                deck.check()
                report = capture.capture_current(transport,output/'raw',**args,
                                                 reset_position=lambda: menu.reset_training(deck,refs))
                paths = verified(report,recipe)
                save(marker,encode(report).encode(),immutable=True)
                status = 'captured'
            results.extend(paths)
            save(progress,encode(dict(state,status=status)).encode())
            print(i,len(jobs),args['character'],args['style'],status,len(paths),flush=True)
        except (Exception,KeyboardInterrupt) as exc:
            save(progress,encode(dict(state,status='stopped',error=str(exc))).encode())
            raise
    if original is not None:
        pair, guard = original
        build = batch_build
        save(progress,encode(dict(status='restoring',build=build,pair=pair,guard=guard)).encode())
        current = probe(build)['pair']
        if current != pair:
            menu.change(deck,current[0],pair[0],pair[1],grid,refs,opponent=config['opponent'])
            wait_loaded(probe,build,pair)
        menu.restore_guard(deck,refs,guard)
        probe(build,pair)
        recovery.unlink()
    return results


def skip_measured_basics(jobs, qa, build):
    # Use only sealed captures with a matching build, slot, opponent and duration.
    from .training_coverage import receipts, sequence
    if not (qa/'training-batch').is_dir():
        return jobs,0
    # A directional prefix or a non-basic chord cannot be a two-frame normal.
    pairs={tuple(recipe['pair']) for args,recipe in jobs for t in recipe['trials']
           if len(t['command'])==2 and t['command'][0][0] in capture.MASKS[args['style']]}
    if not pairs:
        return jobs,0
    known=receipts(qa,build,only_basics=True,pairs=pairs)
    remaining=[]
    skipped=0
    for args,recipe in jobs:
        done=known.get((args['character'],args['style'],'training-batch'),set())
        labels=[t['route'] for t in recipe['trials']
                if (sequence(t['command']),t['tail'],*recipe['pair'][2:]) not in done]
        skipped+=len(recipe['trials'])-len(labels)
        if labels:
            options=dict(args,routes=labels)
            remaining.append((options,capture.plan(**options)))
    return remaining,skipped


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['plan','prepare','run','remove','probe'],nargs='?',default='plan')
    parser.add_argument('--config',type=Path,default=DEFAULT)
    parser.add_argument('--only',type=int,nargs='+')
    parser.add_argument('--style',choices=['modern','classic'])
    parser.add_argument('--masks',nargs='+',type=int)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--compare',type=Path,help='prior training.sqlite3 to compare')
    parser.add_argument('--official',type=Path,help='official-frames.json to expand in a separate archive')
    parser.add_argument('--inputs',nargs='+',help='specific route labels from official_routes')
    args = parser.parse_args(argv)
    if args.inputs and not args.official:
        parser.error('--inputs requires --official')
    routes=None
    if args.official:
        if args.compare or args.masks or args.action not in ('run','plan'):
            parser.error('--official is for plan/run without masks or normal comparison')
        from .official_routes import routes as expand
        catalog=expand(json.loads(args.official.read_bytes()))
        routes=catalog['routes']
        print('Official input candidates:',len(routes),'including probes without a source:',
              sum(not r['sources'] for r in routes),'deferred branches:',len(catalog['deferred']),flush=True)
    config = json.loads(args.config.read_bytes())
    styles = [args.style] if args.style else None
    grid,jobs = schedule(config,capture.BUILD,args.only,styles,args.masks,routes,args.inputs)
    if args.action=='plan':
        for job,recipe in jobs:
            print(job['character'],job['style'],[t.get('route', t['command'][0][0]) for t in recipe['trials']])
        print(len(jobs),'jobs,',sum(len(r['trials']) for _,r in jobs),'trials')
        return
    deck = Deck(config)
    if args.action in ('prepare','remove'):
        deck.setup(args.action=='remove')
        print('QA',args.action,'complete. Restart the game before using the new configuration.')
        return
    build = deck.build()
    grid,jobs = schedule(config,build,args.only,styles,args.masks,routes,args.inputs)
    output = (args.output or Path(config['output']))/build.split(':')[1]/'qa'/('training-routes' if args.official else 'training-batch')
    output.mkdir(parents=True,exist_ok=True)
    if args.official:
        jobs,skipped=skip_measured_basics(jobs,output.parent,build)
        print('Verified identical basic inputs skipped:',skipped,flush=True)
        if not jobs and not (output/'restore-pending.json').exists():
            return
    if args.action=='run' and args.compare:
        check_baseline(args.compare,output/'training.sqlite3')
    with deck:
        transport = capture.SSHTransport(deck.host,deck.remote_dir,socket=deck.socket)
        if args.action=='probe':
            print(encode(capture.probe_current(transport,output,build=build)))
            return
        from . import training_menu
        paths = execute(config,grid,jobs,output,deck,transport,training_menu,restore_build=build)
    count = export(paths,output)
    if args.compare:
        compare(args.compare,output/'training.sqlite3',output/'changes.csv')
    save(output/'progress.json',encode(dict(status='completed',build=build,jobs=len(jobs),
                                             trials=len(paths),archived=count)).encode())
    print(count,'unique captures in',output.resolve())


if __name__=='__main__':
    main()
