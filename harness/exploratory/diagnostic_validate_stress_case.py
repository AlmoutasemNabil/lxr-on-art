"""Validate controlled ordering, actual compiled stores, reference exposure and sanity.

Exit status alone never establishes either a clean pass or a detected omission.
Stdout/stderr remain separate streams; only stderr events get a total order.
"""
import json
from pathlib import Path
from diagnostic_cycle_validator import validate as validate_cycle
from cm_reference_validator import validate as validate_references

def require(ok,message):
    if not ok:raise AssertionError(message)

def parse(directory):
    d=Path(directory)
    stdout=[json.loads(line) for line in (d/'stdout.jsonl').read_text().splitlines() if line.startswith('{')]
    raw=[]
    for number,line in enumerate((d/'stderr.log').read_text().splitlines()):
        for prefix in ('LXR_AUDIT ','LXR_COLLECTION ','LXR_GATE_SNAPSHOT ','LXR_WEAK_EXPOSURE '):
            if line.startswith(prefix):raw.append((number,prefix.strip(),json.loads(line[len(prefix):])));break
    return stdout,raw

def sanity_check(raw):
    selected={r['pause']:(n,r) for n,k,r in raw if k=='LXR_AUDIT' and r.get('event')=='pause_selected'}
    expected={pause for pause,(_,r) in selected.items() if r['kind'] in ('FinalMark','Full')}
    found=[]
    for pause in sorted(expected):
        event_rows=[(n,r) for n,k,r in raw if k=='LXR_AUDIT' and r.get('pause')==pause
                and r.get('event','').startswith('sanity_traversal_')]
        events=[(n,r['event']) for n,r in event_rows]
        require([e for _,e in events]==['sanity_traversal_begin','sanity_traversal_scanned','sanity_traversal_completed'],
                'missing genuine complete sanity traversal for pause '+str(pause))
        require(selected[pause][0]<events[0][0]<events[1][0]<events[2][0],'sanity event order')
        metrics=event_rows[1][1]
        fields=('root_slots','root_nodes','visited_objects','native_edges')
        require(all(isinstance(metrics.get(k),int) and metrics[k]>=0 for k in fields),'sanity traversal counts missing or invalid')
        require(metrics['root_slots']+metrics['root_nodes']>0 and metrics['visited_objects']>0,'empty sanity traversal')
        found.append({'pause':pause,'kind':selected[pause][1]['kind'],'events':events,
                      'counts':{k:metrics[k] for k in fields}})
    require(found,'no completed-cycle sanity evidence')
    return found

def controlled_pause_check(raw,before_line,after_line,mutation):
    """Reconcile every winning natural trigger with its selected and completed pause.

    A fault may abort inside FinalMark before its completion record is emitted.
    """
    triggers=[(n,r) for n,k,r in raw if k=='LXR_AUDIT' and r.get('event')=='trigger']
    selected=[(n,r) for n,k,r in raw if k=='LXR_AUDIT' and r.get('event')=='pause_selected']
    completed=[(n,r) for n,k,r in raw if k=='LXR_COLLECTION']
    require(len(triggers)==len(selected)>=2,'missing or unmatched controlled pause selection')
    kinds=('RefCount','InitialMark','FinalMark','Full')
    names=('RefCount','Initial','Final','Full')
    require(sum(r['kind']=='InitialMark' for _,r in selected)==1 and
            sum(r['kind']=='FinalMark' for _,r in selected)==1 and
            all(r['kind']!='Full' for _,r in selected),'expected one Initial/Final pair without Full')
    previous=(0,0,0,0)
    for index,((trigger_line,trigger),(select_line,selection)) in enumerate(zip(triggers,selected),1):
        require(trigger['pause']==selection['pause']==index and trigger_line<select_line,
                'winning trigger/selection order or pause id mismatch')
        kind=selection['kind']
        require(kind in kinds and selection['user'] is False and
                selection['emergency'] is False,'non-natural or emergency controlled pause')
        expected_reasons=('allocation_policy_poll','concurrent_closing_worker') if kind=='FinalMark' else ('allocation_policy_poll',)
        require(trigger['reason'] in expected_reasons,'controlled pause did not use allocation policy')
        if kind=='InitialMark':require(select_line<before_line,'Initial selected after gate snapshot')
        if kind=='FinalMark':require(after_line<select_line,'Final selected before controlled write')
        if index<=len(completed):
            done_line,record=completed[index-1]
            current=tuple(record[name] for name in names)
            require(all(type(v) is int and v>=0 for v in current),'invalid completed count vector')
            expected=list(previous);expected[kinds.index(kind)]+=1
            require(select_line<done_line and current==tuple(expected),
                    'selected pause did not produce exact completed count increment')
            if index<len(triggers):
                require(done_line<triggers[index][0], 'next pause triggered before prior completion')
            previous=current
    require(len(completed)==len(selected) if mutation=='none' else
            len(completed) in (len(selected)-1,len(selected)),
            'missing or extra controlled pause completion')
    if len(completed)<len(selected):
        require(mutation!='none' and selected[-1][1]['kind']=='FinalMark' and
                previous[1:]==(1,0,0),'only mutant Final may abort before completion')
    else:
        require(previous[1:]==(1,1,0),'completed controlled cycle mismatch')
    initial_done=[n for n,r in completed if r['Initial']==1 and r['Final']==r['Full']==0]
    require(initial_done and initial_done[0]<before_line,'gate did not follow completed Initial')
    return {'selected':[(r['pause'],r['kind']) for _,r in selected],
            'completed':list(previous),'final_aborted':len(completed)<len(selected)}

def validate(directory,case,mode,seed,mutation,exit_code,require_sanity=True):
    d=Path(directory);output,raw=parse(d)
    def one(event):
        rows=[r for r in output if r.get('event')==event]
        require(len(rows)==1,'missing/duplicate '+event);return rows[0]
    require(one('timing_seed')['seed']==seed,'seed mismatch')
    if case in ('cycle','references'):
        require(mutation=='none' and exit_code==0,'legacy concurrent process failed')
        evidence=validate_cycle(d,require_sanity=require_sanity) if case=='cycle' else validate_references(d/'stdout.jsonl',d/'stderr.log')
        if case=='references':
            q=one('references_final_only_endpoint')
            require((q['initial'],q['final'],q['full'],q['finalized'],q['child_seen'])==(1,1,0,1,0x51a7),'Final-only finalizer endpoint')
            require(not q['weak_present'] and q['soft_present'] and q['ordinary_phantom_enqueued'],'Final-only reference result')
            evidence['explicit_final_only_endpoint']=q
    else:
        require(case in ('satb','weak-java','weak-jni'),'unknown controlled case')
        promoted=one('mutation_graph_promoted');target=promoted['target']
        require(promoted['case']==case and promoted['mode']==mode,'fixture case mismatch')
        require(promoted['counts'][0]>=1 and promoted['counts'][1:]==[0,0,0],'missing RC promotion')
        watched=[r for _,k,r in raw if k=='LXR_AUDIT' and r.get('event')=='watch_registered']
        require(len(watched)==2 and {r['watch'] for r in watched}=={0,1},'watch registration')
        require(next(r['address'] for r in watched if r['watch']==0)==target,'target watch mismatch')
        gate=[(n,r) for n,k,r in raw if k=='LXR_GATE_SNAPSHOT']
        require(len(gate)==2 and [r['stage'] for _,r in gate]==[0,1],'missing controlled snapshots')
        (before_line,before),(after_line,after)=gate
        for q in (before,after):
            require(q['target']==target and q['gate']&7==7 and q['gate']&24==0,'invalid scan order or released gate')
            require(q['initial']==1 and q['final']==q['full']==0,'store outside active marking')
        require(before['target_status']==7 and before['destination']==0,'target not white or destination already holds it')
        require(after['destination']==target and after['temporary_source']==0,'target publication/source cleanup missing')
        require(before_line<after_line,'snapshot order')
        pauses=controlled_pause_check(raw,before_line,after_line,mutation)
        trace_events=[(n,r) for n,k,r in raw if k=='LXR_AUDIT']
        owner=[n for n,r in trace_events if r.get('event')=='stress_owner_scanned']
        parked=[n for n,r in trace_events if r.get('event')=='stress_worker_parked']
        releases=[n for n,r in trace_events if r.get('event')=='stress_gate_released']
        require(len(owner)==len(parked)==len(releases)==1,'gate event multiplicity')
        # WORKER_PARKED is published after the worker drops ART shared access,
        # before it emits the parked note. An Acquire snapshot with gate bit 4
        # may therefore precede that note. The same worker emitted the owner
        # note before dropping shared access; snapshot/release notes are from
        # the mutator in program order.
        require(owner[0]<parked[0] and owner[0]<before_line<after_line<releases[0],
                'gate/native observation ordering')
        require(not any(r.get('event') in ('stress_gate_timeout','stress_gate_pause_started') for _,r in trace_events),'gate aborted')
        compiled=[r for r in output if r.get('event')=='compiled']
        if mode=='interpreted':require(not compiled and after['compiled_prewrites']==before['compiled_prewrites'],'unexpected compiled execution')
        else:
            require({r['name'] for r in compiled}=={'single','clearSource'} and len(compiled)==2,'compiled code proof missing')
            for row in compiled:require((d/'code'/(row['name']+'.bin')).stat().st_size==row['bytes']>0,'code bytes missing')
            require(after['compiled_prewrites']>before['compiled_prewrites'],'no actual generated prewrite during mark')
        if case=='satb':
            # JNI arms GetRawData<sizeof(HeapReference<Object>)>(0). This
            # restricted x86_64 fixture uses a 12-byte Object[] header.
            source_slot=promoted['source']+12
            observed=[(n,r) for n,r in trace_events if r.get('event')=='compiled_store_old_value_observed']
            require(len(observed)==1 and before_line<observed[0][0]<after_line and
                    observed[0][1]['slot']==source_slot and observed[0][1]['target']==target,
                    'exact compiled S[0] old-target log not observed inside gate')
            selected_old=[(n,r) for n,r in trace_events if r.get('event')=='compiled_store_old_value_selected']
            if mutation=='compiled-satb':
                require(len(selected_old)==1 and observed[0][0]<selected_old[0][0]<after_line and
                        selected_old[0][1]['slot']==source_slot and selected_old[0][1]['target']==target,
                        'mutant did not select the exact compiled S[0] old value')
            else:require(not selected_old,'unexpected compiled SATB selection')
        if case!='satb':
            route='java' if case=='weak-java' else 'jni'
            exposures=[(n,r) for n,k,r in raw if k=='LXR_WEAK_EXPOSURE' and r['target']==target]
            require(exposures and all(r['path']==route and before_line<n<after_line for n,r in exposures),'weak route not proven mid-mark')
            require(all(r['suppressed']==(mutation!='none') for _,r in exposures),'wrong weak control state')
        omitted=[r for _,r in trace_events if r.get('event')=='compiled_satb_packet_suppressed']
        if mutation=='compiled-satb':
            require(case=='satb' and len(omitted)==1,'exact compiled SATB omission not observed')
            suppression_line=next(n for n,r in trace_events if r.get('event')=='compiled_satb_packet_suppressed')
            require(after_line<suppression_line,'SATB packet suppressed before strong publication')
        else:require(not omitted,'unexpected SATB omission')
        selections={r['pause']:r for _,r in trace_events if r.get('event')=='pause_selected'}
        require(not any(r['kind']=='Full' for r in selections.values()),'Full fallback')
        retired=[r for _,r in trace_events if r.get('event') in ('identity_retired','identity_bulk_cleared') and r.get('first_at_address')]
        if mutation=='none':
            require(exit_code==0,'ART failed')
            require(not retired,'premature watched identity retirement')
            endpoint=one('mutation_final_endpoint')
            require(endpoint['counts'][1:]==[1,1,0],'missing exact Initial/Final pair')
            require(endpoint['first_state']==endpoint['second_state']==1 and endpoint['first_status']&2 and endpoint['second_status']&2,'target no longer allocated')
            require(endpoint['destination']==endpoint['target']==target,'strong destination lost target')
            require(one('unexposed_weak_control')['cleared'] is True,'unexposed weak control')
            require(one('fixture_result')=={'event':'fixture_result','case':case,'mode':mode,'status':'passed'},'fixture did not pass')
        else:
            require(exit_code!=0,'omitted barrier escaped detection')
            require(any(r['watch']==0 and r['address']==target and selections[r['pause']]['kind']=='FinalMark' for r in retired),
                    'failure was not observed premature target retirement at Final')
            first_retired_line=next(n for n,r in trace_events if r in retired and r['watch']==0 and r['address']==target)
            final_line=next(n for n,r in trace_events if r.get('event')=='pause_selected' and r['kind']=='FinalMark')
            require(after_line<final_line<first_retired_line,'target retired before publication or Final selection')
            if mutation=='compiled-satb':
                require(suppression_line<first_retired_line,'target retired before omitted SATB packet')
            # With sanity enabled, the genuine traversal can abort before the
            # Java endpoint. The prior native snapshot proves B still points T.
        evidence={'status':'passed' if mutation=='none' else 'expected_premature_reclamation',
                  'target':target,'gate_snapshots':[before,after],'retirements':retired,
                  'compiled_prewrites':after['compiled_prewrites']-before['compiled_prewrites'],
                  'controlled_pauses':pauses}
    if mutation=='none':
        summary=one('timing_summary');require(summary['seed']==seed and summary['jitter_calls']>0,'timing choices absent')
        if require_sanity:evidence['sanity']=sanity_check(raw)
    evidence.update(seed=seed,case=case,mode=mode,mutation=mutation)
    return evidence
