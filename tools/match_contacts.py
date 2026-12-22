"""Observe native contacts during confirmed match action intervals."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re

from . import cpu_match_audit as audit
from . import match_execution as execution
from .archive_io import encode, save

ATTACK_STATES = {'ATCK', 'SPECIAL', 'SUPER'}


def classify(current, previous):
    """FootworkCoach/contact.lua: use stun evidence to classify a contact."""
    hp = current.get('hp')
    old_hp = previous.get('hp')
    loss = audit.number(hp) and audit.number(old_hp) and hp < old_hp
    hitstun, blockstun = current.get('hitstun'), current.get('blockstun')
    old_hitstun, old_blockstun = previous.get('hitstun'), previous.get('blockstun')
    hit = audit.number(hitstun) and audit.number(old_hitstun) and hitstun > old_hitstun
    block = audit.number(blockstun) and audit.number(old_blockstun) and blockstun > old_blockstun
    if hit and block:
        return 'damage_unknown'
    no_hit = audit.number(hitstun) and hitstun==0
    no_block = audit.number(blockstun) and blockstun==0
    if hit and no_block:
        return 'hit'
    if block and no_hit:
        return 'block'
    if loss:
        if audit.number(blockstun) and blockstun > 0 and no_hit:
            return 'block'
        if audit.number(hitstun) and hitstun > 0 and no_block:
            return 'hit'
        return 'damage_unknown'
    return None


def compact(row):
    players = [dict(audit.compact_player(p), input_absolute=p.get('input_absolute')) for p in row['players']]
    return dict(location=audit.location(row), players=players)


def observations(previous, current, phase):
    """Record contact and health changes for both targets at a contiguous frame."""
    audit.require(audit.adjacent(previous,current), 'contact transition clock is not adjacent')
    result = []
    for side,(old,now) in enumerate(zip(previous['players'],current['players']),1):
        kind = classify(now,old)
        loss = old['hp']-now['hp'] if audit.number(old.get('hp')) and audit.number(now.get('hp')) else None
        if kind is None and (loss is None or loss==0):
            continue
        result.append(dict(target_side=side, kind=kind, hp_loss=loss, phase=phase,
                           before=compact(previous), at=compact(current)))
    return result


def end_reason(previous, current, side):
    old, now = previous['players'][side-1], current['players'][side-1]
    if not audit.integer(now.get('action_id')) or not isinstance(now.get('state_name'),str):
        return 'action_identity_unknown'
    if now.get('state_name')=='DAMAGE':
        return 'entered_damage_state'
    if now.get('state_name')=='HOLD':
        return 'entered_hold_state'
    if now.get('action_id')!=old.get('action_id'):
        return 'next_attack_action' if now.get('state_name') in ATTACK_STATES else 'action_changed'
    if now.get('state_name')!=old.get('state_name'):
        return 'state_changed'
    if not audit.number(old.get('action_frame')) or not audit.number(now.get('action_frame')):
        return 'action_timing_unknown'
    if now['action_frame']<old['action_frame']:
        return 'same_action_restart'
    return None


def trace(frames, start_index, side, round_ends):
    """Follow one native action until the first action/state/clock boundary."""
    start = frames[start_index]
    audit.require(start_index>0 and audit.adjacent(frames[start_index-1],start), 'action start lacks prior native frame')
    previous = frames[start_index-1]
    contacts = []
    counts = Counter()
    first = {}
    index = start_index
    end = None
    exit_events = []
    while index<len(frames):
        current = frames[index]
        if index>start_index:
            if current['round']!=previous['round']:
                end = 'round_boundary'
            elif not audit.adjacent(previous,current):
                end = 'native_frame_gap'
            else:
                end = end_reason(previous,current,side)
            if end:
                # Preserve the first changed frame separately, without counting
                # it inside the preceding action's contact interval.
                if audit.adjacent(previous,current):
                    exit_events=observations(previous,current,'exit_transition')
                break
        phase = 'start_frame' if index==start_index else 'action_interval'
        for event in observations(previous,current,phase):
            target=event['target_side']
            if event['kind'] is not None:
                counts[target]+=1
                event['contact_ordinal']=counts[target]
                first.setdefault(target,audit.location(current))
            contacts.append(event)
        previous=current
        index+=1
    next_frame = frames[index] if index<len(frames) else None
    if end is None:
        end = 'round_terminal' if (previous['round'],previous['source']) in round_ends else 'capture_end'
    # A new round without a confirmed exact terminal remains a boundary, and
    # the missing terminal evidence is explicit.
    return dict(start=compact(start), prior_to_start=compact(frames[start_index-1]),
                last_in_action=compact(previous), frames_checked=index-start_index,
                observations=contacts, first_contact_by_target=first, contacts_by_target=dict(counts),
                termination=dict(reason=end, subsequent_contacts_unknown=end=='next_attack_action',
                                 next_observed=compact(next_frame) if next_frame else None,
                                 exact_round_terminal=(previous['round'],previous['source']) in round_ends,
                                 exit_is_round_terminal=bool(next_frame and audit.adjacent(previous,next_frame)
                                                             and (next_frame['round'],next_frame['source']) in round_ends),
                                 exit_observations=exit_events))


def normal_reference(links, prior, own, side):
    """Accept only a consistent direct ground-normal trace in the observed setup."""
    edge = links[0]['execution']
    mapping = edge.get('normal_mapping') or {}
    command = mapping.get('command')
    style = own.get('style')
    if (mapping.get('status') != 'observed_training_candidate' or not isinstance(command,str)
            or style not in ('classic','modern') or not re.fullmatch(
                r'(2\+)?[LMH][PK]' if style=='classic' else r'(2\+)?[LMH]', command)):
        return None
    if any(link['execution'].get('normal_mapping') != mapping
           or any(link['execution'].get(k) != edge.get(k) for k in ('character','style','slot','mask','facing_right'))
           for link in links):
        return dict(reason='ambiguous_linked_decisions')
    observations = [obs for obs in mapping['observations'] if obs['slot']==side
                    and obs['facing_right'] is own.get('facing_right') and obs['jump_direction'] is None
                    and obs.get('before_state')==prior.get('state_name')]
    signatures = set()
    press_lengths = set()
    used = []
    for obs in observations:
        segments, strike = obs.get('segments'),obs.get('first_strike_frame')
        if not segments or not audit.integer(strike):
            continue
        if not isinstance(segments,list):
            return dict(reason='invalid_reference_segments')
        parts = []
        for seg in segments:
            if not isinstance(seg,dict):
                return dict(reason='invalid_reference_segments')
            action, first, last = seg.get('action_id'),seg.get('first'),seg.get('last')
            if (not audit.integer(action) or action<0 or not all(audit.number(n) and int(n)==n for n in (first,last))
                    or not 0<=first<=last or parts and action==parts[-1][0]):
                return dict(reason='invalid_reference_segments')
            parts.append((action,int(first),int(last)))
        if parts[0][:2]!=(own['action_id'],0) or not 0<=strike<sum(last-first+1 for _,first,last in parts):
            return dict(reason='invalid_reference_segments')
        # The legacy D3 extraction only recorded two-frame presses. Newer
        # observations can explicitly identify one- or two-frame recipes.
        press = obs.get('press_frames',2)
        if not audit.integer(press) or press not in (1,2):
            return dict(reason='invalid_reference_press')
        press_lengths.add(press)
        signatures.add((tuple(parts),strike))
        used.append(obs)
    if not signatures:
        return dict(reason='no_exact_segment_reference')
    if len(signatures)!=1:
        return dict(reason='conflicting_reference_segments')
    segments,strike = next(iter(signatures))
    if len(segments)==1:
        return dict(reason='single_action_reference')
    return dict(segments=segments,first_strike_frame=strike,press_lengths=sorted(press_lengths),
                observations=used,mask=edge['mask'],command=command)


def native_identity(players):
    if any(not audit.integer(p.get('character')) or p.get('style') not in audit.STYLE.values()
           or type(p.get('facing_right')) is not bool for p in players):
        return None
    return tuple(tuple(p[k] for k in execution.IDENTITY_FIELDS) for p in players)


def normal_followup(frames, start_index, side, links, original, round_ends, other_starts):
    """Record only subsequent native frames that follow the measured action clock."""
    start=frames[start_index]
    prior=frames[start_index-1]
    actor=side-1
    reference=normal_reference(links,prior['players'][actor],start['players'][actor],side)
    if reference is None:
        return None
    if 'reason' in reference:
        if original['termination']['reason']=='next_attack_action':
            return dict(status='unverified',termination=dict(reason=reference['reason']),segments=[])
        return None
    identity=native_identity(start['players'])
    if identity is None:
        return dict(status='followup_not_reached',reference=reference,segments=[],contacts_by_target={},
                    termination=dict(reason='native_identity_or_facing_unknown',last_matched=None,
                                     next_observed=compact(start)))
    reference_segments=reference['segments']
    segment_index=0
    expected_frame=reference_segments[0][1]
    matched_pair=None
    pressed=0
    released=False
    matched_segments=[]
    counts=Counter()
    reason='capture_end'
    index=start_index
    previous=prior
    while index<len(frames):
        current=frames[index]
        own,old=current['players'][actor],previous['players'][actor]
        if current['round']!=previous['round'] or (previous['round'],previous['source']) in round_ends:
            reason='round_boundary';break
        if not audit.adjacent(previous,current):
            reason='native_frame_gap';break
        if index>start_index and (current['round'],current['source']) in other_starts:
            reason='independent_observed_start';break
        if native_identity(current['players'])!=identity:
            reason='native_identity_or_facing_changed';break
        if own.get('state_name')!='ATCK' or any(not audit.number(own.get(k)) or own[k]!=0 for k in ('hitstun','blockstun')):
            reason='attack_interrupted';break
        rel,absolute=own.get('input_relative'),own.get('input_absolute')
        if (not audit.integer(rel) or rel<0 or rel%4==3 or rel%16>=12 or not audit.integer(absolute)
                or audit.expected_absolute(rel,own.get('facing_right'))!=absolute):
            reason='native_input_unknown_or_conflicting';break
        if rel>=16:
            if released or rel!=reference['mask'] or pressed>=max(reference['press_lengths']):
                reason='new_or_extended_press';break
            pressed+=1
        elif not released:
            if pressed not in reference['press_lengths']:
                reason='press_duration_unobserved';break
            released=True
        pair=(own.get('action_id'),own.get('action_frame'))
        if not audit.integer(pair[0]) or not audit.number(pair[1]):
            reason='native_action_clock_unknown';break
        old_stop,now_stop=old.get('hitstop'),own.get('hitstop')
        if not all(audit.integer(v) and v>=0 for v in (old_stop,now_stop)):
            reason='native_hitstop_unknown';break
        # Native records advance the action clock on entering hitstop. Each
        # subsequent frozen tick keeps its action/frame and decrements by one.
        if old_stop>0:
            if pair!=matched_pair or now_stop!=old_stop-1:
                reason='native_hitstop_clock_mismatch';break
        else:
            action,first,last=reference_segments[segment_index]
            if pair!=(action,expected_frame):
                reason='reference_action_clock_mismatch';break
            matched_pair=pair
            matched_index=segment_index
            if expected_frame==last:
                segment_index+=1
                if segment_index<len(reference_segments):
                    expected_frame=reference_segments[segment_index][1]
            else:
                expected_frame+=1
        if matched_index>0:
            if not matched_segments or matched_segments[-1]['reference_segment']!=matched_index:
                matched_segments.append(dict(reference_segment=matched_index,action_id=pair[0],start=compact(current),
                                             frames_checked=0,observations=[]))
            part=matched_segments[-1]
            part['frames_checked']+=1
            part['last']=compact(current)
            for event in observations(previous,current,'normal_followup_interval'):
                if event['kind'] is not None:
                    target=event['target_side']
                    counts[target]+=1
                    event['contact_ordinal']=counts[target]
                part['observations'].append(event)
        previous=current
        index+=1
        if segment_index==len(reference_segments) and now_stop==0:
            reason='reference_sequence_complete';break
    if reason=='capture_end' and (previous['round'],previous['source']) in round_ends:
        reason='round_terminal'
    # Even when a reference changes action on the held button frame, the
    # observed initial press/release still has to match a recorded duration.
    if not released and matched_segments:
        matched_segments=[]
        counts.clear()
        if reason=='reference_sequence_complete':
            reason='press_duration_unobserved'
    return dict(status='matched_followup' if matched_segments else 'followup_not_reached',
                reference=reference,segments=matched_segments,contacts_by_target=dict(counts),
                termination=dict(reason=reason,last_matched=compact(previous) if index>start_index else None,
                                 next_observed=compact(frames[index]) if index<len(frames) else None))


def intervals(frames, samples, edges, side, round_ends=()):
    positions={(row['round'],row['source']):i for i,row in enumerate(frames)}
    decisions={(row['round'],row['source']):row for row in samples}
    native_map={(r['round'],r['source']):r for r in frames}
    audit.require(len(positions)==len(frames) and len(decisions)==len(samples), 'ambiguous native or decision clock')
    audit.require(list(positions)==sorted(positions), 'native frames are out of order')
    groups=defaultdict(list)
    for edge in edges:
        if edge['status']=='observed_start':
            groups[(edge['round'],edge['start'])].append(edge)
    results=[]
    for (round_no,source), links in sorted(groups.items()):
        index=positions[(round_no,source)]
        own=frames[index]['players'][side-1]
        prior=frames[index-1]['players'][side-1] if index>0 else {}
        audit.require(own['state_name'] in ATTACK_STATES and all(edge['expected']==own['action_id'] for edge in links),
                      'action start differs from execution evidence')
        audit.require(index>0 and audit.adjacent(frames[index-1],frames[index])
                      and (own['action_id']!=prior.get('action_id') or own.get('action_frame')==0
                           and audit.number(prior.get('action_frame')) and prior['action_frame']>0),
                      'execution evidence lacks a fresh action start')
        bound=[]
        for edge in links:
            decision=decisions[(round_no,edge['source'])]
            native_at_decision=frames[positions[(round_no,edge['source'])]]
            native=frames[positions[(round_no,edge['readback_source'])]]
            binding_fields=('character','style','facing_right','action_id','action_frame','state_name')
            audit.require(all(p.get(k)==q.get(k) for p,q in zip(decision['players'],native_at_decision['players'])
                              for k in binding_fields), 'same-clock decision and native action differ')
            expected=audit.expected_absolute(edge['mask'],decision['players'][side-1].get('facing_right'))
            observed=native['players'][side-1].get('input_absolute')
            audit.require(edge['input_matched'] is True and decision['decision']['relative_mask']==edge['mask']
                          and edge['source']<=edge['readback_source']<=source
                          and expected is not None and audit.integer(observed) and expected==observed,
                          'execution chain readback differs')
            motion=execution.motion_marker(decision,side)
            audit.require(edge.get('motion')==motion, 'execution motion marker differs')
            link=dict(execution=edge, decision_location=audit.location(decision),
                              decision=decision['decision'], decision_players=compact(decision)['players'],
                              decision_context=decision.get('context'), ingress=decision.get('ingress'),
                              native_at_decision=compact(native_at_decision),
                              native_readback=compact(native))
            if motion is not None:
                chain_status=execution.motion_chain_status(edge,decision,native_map,side)
                audit.require(edge.get('motion_chain')==chain_status,'execution motion chain differs')
                link.update(motion=motion,hud=decision.get('hud'),motion_chain=chain_status)
            bound.append(link)
        chain=dict(round=round_no, action_id=own['action_id'], state_name=own['state_name'],
                   linked_decisions=bound, **trace(frames,index,side,round_ends))
        followup=normal_followup(frames,index,side,bound,chain,round_ends,groups)
        if followup is not None:
            chain['normal_followup']=followup
        results.append(chain)
    return results


def summarize_followups(chains):
    """Keep follow-up observations independent of the original action intervals."""
    statuses,endings,targets,losses,gains=Counter(),Counter(),Counter(),Counter(),Counter()
    segments=frames=0
    for chain in chains:
        followup=chain.get('normal_followup')
        if followup is None:
            continue
        statuses[followup['status']]+=1
        endings[followup['termination']['reason']]+=1
        for segment in followup['segments']:
            segments+=1
            frames+=segment['frames_checked']
            for event in segment['observations']:
                side,loss=event['target_side'],event['hp_loss']
                if loss is not None and loss!=0:
                    (losses if loss>0 else gains)[side]+=abs(loss)
                if event['kind'] is not None:
                    targets[f"{side}:{event['kind']}"]+=1
    return dict(statuses=dict(statuses),ending_reasons=dict(endings),subsequent_segments=segments,
                subsequent_frames=frames,target_contacts=dict(targets),observed_hp_loss=dict(losses),observed_hp_gain=dict(gains))


def summarize(chains):
    targets, exits, first, later, endings = Counter(),Counter(),Counter(),Counter(),Counter()
    hp_loss,hp_gain,exit_loss,exit_gain=Counter(),Counter(),Counter(),Counter()
    motion_links,motion_chains,motion_intervals,motion_contacts,motion_exits=Counter(),Counter(),Counter(),Counter(),Counter()
    intervals_with_contact=0
    for chain in chains:
        endings[chain['termination']['reason']]+=1
        markers=[link.get('motion') for link in chain['linked_decisions']]
        motion_links.update(m['status'] for m in markers if m is not None)
        motion_chains.update(link['motion_chain'] for link in chain['linked_decisions'] if 'motion_chain' in link)
        candidate_ids={m['motion_id'] for m in markers if m and m['status']=='recorded_motion_candidate'}
        # A shared start with ambiguous or incompatible labels remains an
        # ordinary observed action interval.
        motion_id=None
        if len(candidate_ids)==1 and all(link.get('motion_chain')=='native_start_observed' for link in chain['linked_decisions']):
            motion_id=next(iter(candidate_ids))
            motion_intervals[motion_id]+=1
        has_contact=False
        for event in chain['observations']:
            loss=event['hp_loss']
            if loss is not None and loss!=0:
                (hp_loss if loss>0 else hp_gain)[event['target_side']]+=abs(loss)
            if event['kind'] is None:
                continue
            has_contact=True
            key=f"{event['target_side']}:{event['kind']}"
            targets[key]+=1
            if motion_id is not None:
                motion_contacts[f'{motion_id}:{key}']+=1
            (first if event['contact_ordinal']==1 else later)[key]+=1
        intervals_with_contact+=has_contact
        for event in chain['termination']['exit_observations']:
            loss=event['hp_loss']
            if loss is not None and loss!=0:
                (exit_loss if loss>0 else exit_gain)[event['target_side']]+=abs(loss)
            if event['kind'] is not None:
                key=f"{event['target_side']}:{event['kind']}"
                exits[key]+=1
                if motion_id is not None:
                    motion_exits[f'{motion_id}:{key}']+=1
    return dict(action_intervals=len(chains), linked_starts=sum(len(chain['linked_decisions']) for chain in chains),
                intervals_with_contact=intervals_with_contact, interval_frames=sum(chain['frames_checked'] for chain in chains),
                target_contacts=dict(targets), first_target_contacts=dict(first), later_target_contacts=dict(later),
                ending_reasons=dict(endings), exit_target_contacts=dict(exits),
                motion_linked_decisions=dict(motion_links), motion_chains=dict(motion_chains),
                motion_candidate_intervals=dict(motion_intervals),
                motion_candidate_target_contacts=dict(motion_contacts),motion_candidate_exit_target_contacts=dict(motion_exits),
                observed_interval_hp_loss=dict(hp_loss),observed_interval_hp_gain=dict(hp_gain),
                observed_exit_hp_loss=dict(exit_loss),observed_exit_hp_gain=dict(exit_gain))


def run(root, mappings=None):
    evidence=execution.run(root, mappings)
    captures=[]
    all_chains=[]
    for item in evidence['captures']:
        if 'excluded' in item:
            captures.append(item)
            continue
        paths=[root/copy['file'] for source in item['sources'] for copy in (source,*source['duplicate_copies'])]
        run_id,identity,command,data,sources,missing,manifest=audit.load_capture(root,paths)
        audit.require(run_id==item['id'] and identity==item['identity'] and sources==item['sources'] and not missing,
                      'capture source changed after execution analysis')
        frames,samples=data['frames'],data['samples']
        # Recompute the execution links against this exact read of the same bytes.
        links=execution.edges(frames,samples,identity['side'],item['offset'], mappings)
        audit.require(links==item['edges'], 'execution link set changed after source read')
        round_ends={(boundary['round'],boundary['source']) for boundary in data.get('boundaries',[]) if boundary.get('fight_st') in (5,6,7)}
        chains=intervals(frames,samples,links,identity['side'],round_ends)
        all_chains.extend(chains)
        captures.append(dict(id=run_id,identity=identity,command=command,sources=sources,native_checksum_manifest=manifest,
                             native_readback_offset=item['offset'],offset_evidence=item['offset_evidence'],
                             delivery=item.get('delivery'),execution_counts=item['counts'],
                             summary=summarize(chains),normal_followup_summary=summarize_followups(chains),intervals=chains))
    return dict(schema='footwork-coach.match-contacts.v1',build=audit.BUILD,captures=captures,rejected=evidence['rejected'],
                normal_mapping=evidence['normal_mapping'],
                summary=summarize(all_chains),normal_followup_summary=summarize_followups(all_chains),
                normal_followup_scope='Separate temporal contact observations in subsequent ground-normal action segments matched to the scoped training clock. '
                'The original interval and exit counts retain their previous scope and may overlap the first subsequent frame. '
                'A frozen tick requires the preceding native hitstop to be positive, an exact decrement, and the same action frame. '
                'Evidence stops at a new press, clock or identity mismatch, or interruption. '
                'Unobserved continuation frames and attack origin remain unknown.',
                scope='Contacts classified from both targets\' successive native HP and stun observations using the Lua contact rule. '
                'Action intervals include the first native start frame through the last unchanged action/state/frame sequence. '
                'The first changed frame is a separate exit observation; contacts there may also appear as a subsequent interval start. '
                'Motion candidate counts describe intervals with an unambiguous recorded decision and HUD marker. '
                'An action change can precede the first strike of a multi-action command. Zero contacts do not prove a whiff. '
                      'Counts label the target of the observation; attack origin, cause, cancel success and combo success remain unresolved.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('output',type=Path,nargs='?')
    parser.add_argument('--mapping',type=Path,help='reviewed native training normal-mapping.json')
    args=parser.parse_args()
    result=run(args.directory.resolve(),execution.NormalMappings(args.mapping) if args.mapping else None)
    save(args.output or args.directory/'match-contacts.json',encode(result).encode())
    print(result['summary'])
