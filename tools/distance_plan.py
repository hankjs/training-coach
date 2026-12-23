"""Generate reference-only distance changes from an indexed stationary pose."""
from collections import defaultdict
import json


def changes(rows):
    """All changes to candidate contact frames, including holes and disconnected strikes."""
    candidates=defaultdict(list)
    for frame,intervals in rows:
        if intervals is None:
            return None
        for lo,hi in intervals:
            candidates[frame].append((lo,hi))
    edges=sorted({d for intervals in candidates.values() for bounds in intervals for d in bounds})
    output=[]
    for x in edges:
        if x<=0:
            continue
        before=[f for f,b in sorted(candidates.items()) if any(lo<x<=hi for lo,hi in b)]
        after=[f for f,b in sorted(candidates.items()) if any(lo<=x<hi for lo,hi in b)]
        if before==after:
            continue
        reason='contact' if not before or not after else 'timing' if before[0]!=after[0] else 'later_overlap'
        output.append(dict(distance=x,near=before,far=after,reason=reason))
    return output


def stationary(db,metadata,roster,models):
    result=[]
    for cid,character in roster['characters'].items():
        if cid=="common":
            continue
        for pose in (1,2,3,4):
            values=defaultdict(list)
            for move,elapsed,raw in db.execute(
                'SELECT move,elapsed,intervals FROM windows WHERE version=? AND build=? AND target=? '
                'AND style=0 AND action=? AND frame_lo=0',
                (metadata['windows_version'],metadata['build'],cid,pose)):
                values[move].append((elapsed,json.loads(raw) if raw else None))
            if not values:
                continue
            for m in models:
                move=m['action']
                series=values[move]
                complete=sorted(f for f,_ in series)==sorted(f for f,_ in m['sweep'])
                result.append(dict(opponent=int(cid),name=character['name'],target_action=pose,
                                   move=move,command=m['command'],changes=changes(series) if complete else None))
    return dict(build=metadata['build'],windows_version=metadata['windows_version'],
                scope='fixed target style 0 at action frame 0, no target motion, equal height, no hit resolution',
                reference_only=True,counter_verified=False,rows=result)
