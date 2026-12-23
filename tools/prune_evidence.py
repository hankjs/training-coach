"""Prune obsolete derived caches after an audited rebuild. Never remove original evidence."""
import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path

if __package__:
    from .audit_lessons import audit
else:
    from audit_lessons import audit


def valid(value):
    if not re.fullmatch('[0-9a-f]{64}',value):
        raise ValueError('invalid cache version')
    return value


def prune_rows(db,meta,apply):
    counts={}
    for table,keys in [('trials',['version']),('windows',['windows_version']),('jobs',['windows_version']),
                       ('sweeps',['sweep_version','block_version','defense_version'])]:
        active=[valid(meta[k]) for k in keys]
        cond=' FROM '+table+' WHERE build=? AND version NOT IN ('+','.join('?'*len(active))+')'
        args=[meta['build'],*active]
        counts[table]=db.execute('SELECT count(*)'+cond,args).fetchone()[0]
        if apply:
            db.execute('DELETE'+cond,args)
    return counts


def stale_files(root):
    def read(name):
        return json.loads((root/'derived'/(name+'.json')).read_bytes())
    caches={'replays/whiff':'whiff-replay','replays/block':'block-replay',
            'contact-cache':'contact-audit','whiff-plans':'whiff-plan','block-plans':'block-plan'}
    versions={k:valid(read(v)['version']) for k,v in caches.items()}
    versions['cancel-cache']=hashlib.sha256(Path(__file__).with_name('cancel_windows.py').read_bytes()).hexdigest()
    for name,current in versions.items():
        parent=root/name
        if not (parent/current).is_dir() or parent.resolve()!=parent:
            continue
        for folder in parent.iterdir():
            if folder.is_symlink() or folder.name==current or not re.fullmatch('[0-9a-f]{64}',folder.name):
                continue
            for f in folder.glob('*.json'):
                if re.fullmatch('[0-9a-f]{64}',f.stem):
                    yield f
    current=valid(read('adviser-replay')['version'])
    for f in (root/'replays').glob('*.json'):
        if re.fullmatch('[0-9a-f]{64}',f.stem) and f.stem!=current and json.loads(f.read_bytes()).get('version')==f.stem:
            yield f
    active=read('geometry')['file']
    if re.fullmatch(r'geometry-[0-9a-f]{16}\.sqlite3',active) and (root/active).is_file():
        for f in root.glob('geometry-*.sqlite3'):
            if f.name!=active and re.fullmatch(r'geometry-[0-9a-f]{16}\.sqlite3',f.name):
                yield f


def run(root,apply=False):
    root=root.resolve()
    report=audit(root)
    meta=json.loads((root/'derived'/'metadata.json').read_bytes())
    if report['build']!=meta['build']:
        raise ValueError('different game build')
    paths=[p for p in stale_files(root) if p.is_file() and p.resolve()==p]
    print('obsolete files',len(paths),'bytes',sum(p.stat().st_size for p in paths))
    db=sqlite3.connect((root/'evidence.sqlite3').as_uri()+'?mode=rw',uri=True)
    try:
        with db:
            counts=prune_rows(db,meta,apply)
            print('obsolete rows',counts)
        if apply and sum(counts.values()):
            db.execute('VACUUM')
            if db.execute('PRAGMA quick_check').fetchone()!=('ok',):
                raise ValueError('database check failed')
    finally:
        db.close()
    if apply:
        for p in paths:
            p.unlink()
        for parent in {p.parent for p in paths}:
            if re.fullmatch('[0-9a-f]{64}',parent.name) and not any(parent.iterdir()):
                parent.rmdir()
        if audit(root)!=report:
            raise ValueError('lesson audit changed')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    run(args.archive,args.apply)
