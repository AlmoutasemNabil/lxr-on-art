#!/usr/bin/env python3
"""Generate the manuscript and numeric provenance from saved records; never run ART.

SPDX-License-Identifier: Apache-2.0
The narrative templates contain no literal numeric prose. Quantities, protocol
quotes, bibliographic identifiers and tables enter through traceable fragments.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re

TOKEN = re.compile(r'\{\{(\w+)\}\}')
NUMBER = re.compile(r'(?<!\w)[+-]?\d[\d,]*(?:\.\d+)?|\d+')

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    here = Path(__file__).resolve().parent
    parser.add_argument('--results-root', type=Path, default=here.parents[1]/'results/bounded-round')
    parser.add_argument('--baseline-root', type=Path, default=here.parents[1]/'results/exploratory')
    parser.add_argument('--related-work', type=Path, default=here/'related-work.json')
    parser.add_argument('--output', type=Path, default=here)
    args = parser.parse_args()
    files, docs, facts, fragments, fragment_meta = {}, {}, {}, {}, {}

    def load(key, path, public_path):
        raw = path.read_bytes()
        docs[key] = json.loads(raw)
        files[key] = {'path': public_path, 'sha256': sha(raw)}
        return docs[key]

    def source(key, pointer=''):
        return {'file': files[key]['path'], 'sha256': files[key]['sha256'], 'json_pointer': pointer}

    def lookup(key, pointer):
        value = docs[key]
        for part in pointer.strip('/').split('/') if pointer else []:
            value = value[int(part)] if isinstance(value, list) else value[part.replace('~1','/').replace('~0','~')]
        return value

    def record(name, value, sources, expression='direct value', style=None):
        if style == 'integer':
            assert int(value) == value
            display = f'{int(value):,}'
        elif isinstance(style, int):
            display = f'{value:,.{style}f}'
        else:
            display = str(value)
        facts[name] = {'value': value, 'display': display, 'expression': expression, 'sources': sources}
        return display

    def direct(name, key, pointer, style=None, divisor=None):
        value = lookup(key, pointer)
        if divisor is not None:
            return record(name, value/divisor, [source(key,pointer)], f'value / {divisor} (unit conversion)', style)
        return record(name,value,[source(key,pointer)],style=style)

    def frag(name, text, fact_names=(), sources=(), kind='generated'):
        fragments[name] = text
        fragment_meta[name] = {'kind': kind, 'facts': list(fact_names), 'sources': list(sources)}

    def scalar(name, key, pointer, style=None, divisor=None):
        frag(name,direct(name,key,pointer,style,divisor),[name])

    P, B = args.results_root, args.baseline_root
    inputs = {
        'protocol':'protocol.json', 'manifest':'campaign/manifest.json',
        'campaign':'campaign/summary/summary.json', 'gate':'campaign/rc-gate.json',
        'correctness':'correctness-summary.json',
        'controls':'harness-record/closeout/final-controls-v2/summary.json',
        'before':'profile-ranking.json', 'after':'final-profile-ranking.json',
        'minimum':'minimum-heap-sweep-v2-state.json',
        'pre_oom':'OOM-DIAGNOSIS.json', 'post_oom':'POST-METADATA-CACHE-OOM-DIAGNOSIS.json',
        'dirty':'candidate-negative-no-dirty.json',
        'focused':'metadata-validation-tests-summary.json',
        'features':'FEATURE-MATRIX.json', 'context':'runtime-context-candidate.json',
    }
    for key, rel in inputs.items():
        load(key,P/rel,'../../results/bounded-round/'+rel)
    load('historical',B/'campaign-v4/summary/summary.json','../../results/exploratory/campaign-v4/summary/summary.json')
    load('related',args.related_work,'related-work.json')
    camp, gate, checks, manifest = (docs[x] for x in ('campaign','gate','correctness','manifest'))
    assert sum(camp['counts'].values()) == camp['expected_samples'] == len(manifest['samples'])
    assert not any(camp['counts'][k] for k in ('missing','invalid','incomplete'))
    assert checks['status'] == docs['controls']['status'] == 'passed'
    assert not gate['measurement_gate_pass']
    assert not gate['rc_gate_pass'] and not gate['two_x_completion_pass']
    assert all(c['failed'] == c['failure_categories'].get('oom',0) for c in camp['cells'])
    low_cap = min(s['heap_ratio'] for s in manifest['samples'])
    assert all(not c['failed'] or (c['collector']=='LXR' and c['workload']=='cache' and c['heap_ratio']==low_cap) for c in camp['cells'])
    assert checks['stress']['completed_collections']['Full'] == 0
    baseline_cells = {(c['workload'],c['heap_ratio']):c for c in camp['cells'] if c['collector']=='MS'}
    for c in camp['cells']:
        if c['collector']!='LXR' or c['passed']!=c['expected']:continue
        other=baseline_cells[c['workload'],c['heap_ratio']]
        assert other['passed']==other['expected']
        for metric in ('wall_seconds','peak_rss_kib'):
            assert c['metrics'][metric]['median'] > other['metrics'][metric]['median']
        assert c['pauses']['p50_ns'] > other['pauses']['p50_ns']

    selectors = {
        'controls_total':('correctness','/controls/completed'),
        'controls_clean':('correctness','/controls/clean'),
        'controls_faults':('correctness','/controls/expected_faults'),
        'controls_unexpected':('correctness','/controls/unexpected_failures'),
        'stress_cycles':('correctness','/stress/completed_tracing_cycles'),
        'stress_failures':('correctness','/stress/unexpected_failures'),
        'stress_workers':('correctness','/stress/workers'),
        'stress_rc':('correctness','/stress/completed_collections/RefCount'),
        'stress_initial':('correctness','/stress/completed_collections/Initial'),
        'stress_final':('correctness','/stress/completed_collections/Final'),
        'stress_full':('correctness','/stress/completed_collections/Full'),
        'stress_sanity':('correctness','/stress/nonempty_sanity_cycles'),
        'campaign_total':('campaign','/expected_samples'),
        'campaign_passed':('campaign','/counts/passed'),
        'campaign_failed':('campaign','/counts/failed'),
        'replicates':('manifest','/fresh_processes_per_cell'),
        'live_nodes':('manifest','/live_nodes'), 'payload_bytes':('manifest','/payload_bytes'),
        'warmup_ops':('manifest','/warmup_operations'), 'timed_ops':('manifest','/timed_operations'),
        'heap_basis_bytes':('manifest','/live_basis_bytes'),
        'focused_tests':('focused','/tests'),
        'soft_uncleared':('correctness','/soft_before_oom/endpoint/uncleared_at_first_oom'),
        'soft_full':('correctness','/soft_before_oom/native/completed_collections/Full'),
        'pre_oom_aligned':('pre_oom','/rows/0/rust_aligned_bytes'),
        'post_oom_aligned':('post_oom','/first_failed_allocation/mmtk_aligned_bytes'),
        'oom_budget_pages':('post_oom','/heap_pages/total_pages'),
        'oom_used_pages':('post_oom','/heap_pages/charged_used_pages'),
        'oom_reserved_pages':('post_oom','/heap_pages/reserved_pages'),
        'oom_collection_reserve':('post_oom','/heap_pages/collection_reserved_pages'),
        'oom_available_pages':('post_oom','/heap_pages/available_pages'),
        'oom_free_pages':('post_oom','/heap_pages/free_pages'),
        'dirty_exit':('dirty','/exit_code'),
    }
    for name,(key,ptr) in selectors.items(): scalar(name,key,ptr,'integer')
    scalar('stress_seconds','correctness','/stress/actual_endpoint_seconds',2)
    scalar('stress_seed','correctness','/stress/master_seed')
    scalar('stress_failure_rate','correctness','/stress/failures_per_1000_completed_tracing_cycles','integer')
    rate_key = next(k for k in checks['stress'] if k.startswith('failures_per_'))
    denominator = int(re.search(r'per_(\d+)_',rate_key).group(1))
    frag('stress_rate_denominator',record('stress_rate_denominator',denominator,[source('correctness','/stress/'+rate_key)],'denominator parsed from stored field name','integer'),['stress_rate_denominator'])
    scalar('oom_available_kib','post_oom','/heap_bytes/available_pages','integer',1024)
    scalar('dirty_assertion','dirty','/actual_assertion')
    scalar('cpu_affinity','context','/cpus')
    feature_i = next(i for i,x in enumerate(docs['features']['features']) if x['feature']=='Execution platform')
    scalar('platform_description','features',f'/features/{feature_i}/state')
    ratios = sorted(set(s['heap_ratio'] for s in manifest['samples']))
    frag('low_ratio',record('low_ratio',min(ratios),[source('manifest','/samples')],'minimum heap_ratio in manifest'),['low_ratio'])
    frag('heap_ratios',' and '.join(record(f'ratio.{i}',x,[source('manifest','/samples')],'distinct sorted heap_ratio') for i,x in enumerate(ratios)),[f'ratio.{i}' for i in range(len(ratios))])
    caps = docs['protocol']['fixed_workload_and_heaps']['heap_caps_bytes']
    frag('heap_caps_bytes',' and '.join(direct(f'cap.{i}','protocol',f'/fixed_workload_and_heaps/heap_caps_bytes/{i}','integer') for i in range(len(caps))),[f'cap.{i}' for i in range(len(caps))])
    lows = [c for c in gate['cells'] if c['workload']=='cache' and c['heap_ratio']==min(ratios)]
    assert len(lows)==1
    low_i=gate['cells'].index(lows[0]);scalar('cache_low_passed','gate',f'/cells/{low_i}/completed_runs','integer')
    rcvals=[c['rc_pooled_p50_ns'] for c in gate['cells'] if c['rc_pooled_p50_ns'] is not None]
    for name,fn in [('rc_min_ms',min),('rc_max_ms',max)]:
        frag(name,record(name,fn(rcvals)/1e6,[source('gate','/cells')],f'{fn.__name__}(successful-cell rc_pooled_p50_ns) / 1e6',2),[name])
    scalar('rc_threshold_ms','gate','/threshold_ns_strictly_below','integer',1e6)
    paircounts=Counter(x['status'] for x in camp['checksum_comparisons'])
    assert not any(k not in ('matched','incomplete') for k in paircounts)
    for name,status in [('checksum_matched','matched'),('checksum_incomplete','incomplete')]:
        frag(name,record(name,paircounts[status],[source('campaign','/checksum_comparisons')],f'count(status=={status})','integer'),[name])

    # Worker counts and actual control grouping are derived from raw receipts.
    worker_counts=[]; worker_sources=[]
    for sample in manifest['samples']:
        if sample['collector']!='LXR':continue
        key='raw.'+sample['label']; rel='runs/'+sample['label']+'/run.json'
        raw=load(key,P/rel,'../../results/bounded-round/'+rel)
        if raw['status']=='passed':
            worker_counts.append(len({x['tid'] for x in raw['metrics']['lxr_pause_phases']}))
            worker_sources.append(source(key,'/metrics/lxr_pause_phases'))
    assert min(worker_counts)==max(worker_counts)
    frag('gc_workers',record('gc_workers',max(worker_counts),worker_sources,'maximum distinct GC-worker TIDs per successful measurement process','integer'),['gc_workers'])
    groups=defaultdict(Counter)
    for r in docs['controls']['runs']:
        expected=r['status']=='expected_premature_reclamation'
        assert r['status'] in ('passed','expected_premature_reclamation')
        assert expected==(r['mutation']!='none')
        groups[r['case']]['deliberate' if expected else 'clean']+=1
    assert sum(sum(v.values()) for v in groups.values())==checks['controls']['completed']
    names={'cycle':'Cycle and phase transitions','references':'Reference/finalizer handling','satb':'Compiled-store SATB','weak-java':'Java weak exposure','weak-jni':'JNI weak-global exposure'}
    rows=['| Control group | Clean outcomes | Detected deliberate faults |','|---|---:|---:|']; ids=[]
    for group,counts in sorted(groups.items()):
        vals=[]
        for kind in ('clean','deliberate'):
            name=f'control.{group}.{kind}';ids.append(name)
            vals.append(record(name,counts[kind],[source('controls','/runs')],f'count(case=={group}, outcome=={kind})','integer'))
        rows.append('| '+names.get(group,group)+' | '+' | '.join(vals)+' |')
    frag('control_table','\n'.join(rows),ids)

    # Original wording is preserved, not normalized by the prose renderer.
    protocol=docs['protocol']
    quote='Hypothesis\n\n> '+protocol['hypothesis']+'\n\nFalsification and stop criteria\n\n'+'\n\n'.join('> '+x for x in protocol['falsification_and_stop'])
    frag('pre_registration',quote,sources=[source('protocol','/hypothesis'),source('protocol','/falsification_and_stop')],kind='verbatim protocol')

    quantiles=[k for k in camp['cells'][0]['pauses'] if re.fullmatch(r'p\d+_ns',k)]
    quantiles.sort(key=lambda x:int(re.search(r'\d+',x).group()))
    qlabels=[k.removesuffix('_ns') for k in quantiles]
    table=['| Workload | Cap/basis | Collector | Completed | Wall s | GC CPU % | '+' / '.join(qlabels)+' / max ms | RSS MiB |', '|---|---:|---|---:|---:|---:|---:|---:|']; ids=[]
    def cellval(name,value,key,ptr,expr='direct value',style=2):
        if value is None:return '—'
        ids.append(name);return record(name,value,[source(key,ptr)],expr,style)
    for i,c in enumerate(camp['cells']):
        ptr=f'/cells/{i}';prefix='table.'+str(i);m=c['metrics'];q=c['pauses']
        ratio=cellval(prefix+'.ratio',c['heap_ratio'],'campaign',ptr+'/heap_ratio',style=None)
        passed=cellval(prefix+'.passed',c['passed'],'campaign',ptr+'/passed',style='integer')
        total=cellval(prefix+'.expected',c['expected'],'campaign',ptr+'/expected',style='integer')
        metrics=[]
        for field,scale in [('wall_seconds',1),('gc_cpu_share',.01),('peak_rss_kib',1024)]:
            v=m[field]['median'];metrics.append(cellval(prefix+'.'+field,v/scale if v is not None else None,'campaign',ptr+'/metrics/'+field+'/median',f'value / {scale}'))
        pauses=[cellval(prefix+'.'+field,q[field]/1e6 if q[field] is not None else None,'campaign',ptr+'/pauses/'+field,'nanoseconds / 1e6') for field in quantiles+['max_ns']]
        table.append(f"| {c['workload']} | {ratio}× | {c['collector']} | {passed}/{total} | {metrics[0]} | {metrics[1]} | {' / '.join(pauses)} | {metrics[2]} |")
    frag('measurement_table','\n'.join(table),ids,[source('campaign','/cells/0/pauses')])
    ids=[]; rows=['| LXR workload | Cap/basis | Completed | Timed RC pauses | RC-only pooled median ms | Per-process median range ms |','|---|---:|---:|---:|---:|---:|']
    for i,c in enumerate(gate['cells']):
        ptr=f'/cells/{i}';pre=f'gate.{i}';vals=[]
        for field in ('heap_ratio','completed_runs','expected_runs','rc_pooled_count'):
            vals.append(cellval(pre+'.'+field,c[field],'gate',ptr+'/'+field,style='integer'))
        med=cellval(pre+'.median',c['rc_pooled_p50_ns']/1e6 if c['rc_pooled_p50_ns'] is not None else None,'gate',ptr+'/rc_pooled_p50_ns','nanoseconds / 1e6')
        runmed=[r['rc_pause_p50_ns'] for r in c['runs'] if r['rc_pause_p50_ns'] is not None]
        span='—'
        if runmed:span='–'.join(cellval(pre+'.'+label,fn(runmed)/1e6,'gate',ptr+'/runs',f'{label}(per-run rc_pause_p50_ns) / 1e6') for label,fn in [('min',min),('max',max)])
        rows.append(f'| {c["workload"]} | {vals[0]}× | {vals[1]}/{vals[2]} | {vals[3]} | {med} | {span} |')
    frag('gate_table','\n'.join(rows),ids)

    def contributor_name(s):
        if s=='native_owner_rescan':return 'Native-owner rescan'
        if 'ScanVmSpaceRootObjects' in s:return 'Image-root object scanning'
        if 'ProcessIncs' in s:return 'Mature increments/promotion' if ', 2>' in s else 'Nursery increments/promotion'
        if 'ProcessDecs' in s:return 'RC decrements'
        if 'FinishRC' in s:return 'FinishRC retirement cleanup'
        return s
    combined=[]; ids=[]
    for key,label in [('before','Before combined changes'),('after','After combined changes')]:
        p=docs[key]
        frag('profile_'+key+'_processes',record('profile_'+key+'_processes',len(p['runs']),[source(key,'/runs')],'number of profile process records','integer'),['profile_'+key+'_processes'])
        scalar('profile_'+key+'_rc',key,'/timed_rc_pauses','integer')
        rows=[label,'','| Contributor | Mean exclusive worker CPU ms/RC | CPU share % |','|---|---:|---:|']
        for i,c in enumerate(p['top5']):
            ms=cellval(f'profile.{key}.{i}.ms',c['mean_cpu_ns_per_rc']/1e6,key,f'/top5/{i}/mean_cpu_ns_per_rc','nanoseconds / 1e6',3)
            pct=cellval(f'profile.{key}.{i}.pct',c['cpu_fraction']*100,key,f'/top5/{i}/cpu_fraction','fraction * 100')
            rows.append(f'| {contributor_name(c["scope"])} | {ms} | {pct} |')
        combined.append('\n'.join(rows))
    frag('profile_tables','\n\n'.join(combined),ids)
    entries={}
    for key in ('before','after'):
        for label,needle in [('native','native_owner_rescan'),('image','ScanVmSpaceRootObjects')]:
            i=next(i for i,x in enumerate(docs[key]['all_contributors']) if needle in x['scope'])
            entries[key,label]=(i,docs[key]['all_contributors'][i])
    for name,key,label,digits in [('native_before_ms','before','native',3),('native_after_ms','after','native',5),('image_after_ms','after','image',3)]:
        i,c=entries[key,label];scalar(name,key,f'/all_contributors/{i}/mean_cpu_ns_per_rc',digits,1e6)
    i,c=entries['after','image'];scalar('image_after_share','after',f'/all_contributors/{i}/cpu_fraction',2,.01)
    frag('image_packets_per_rc',record('image_packets_per_rc',c['calls']/docs['after']['timed_rc_pauses'],[source('after',f'/all_contributors/{i}/calls'),source('after','/timed_rc_pauses')],'calls / timed_rc_pauses','integer'),['image_packets_per_rc'])
    for name,key,average in [('native_visits_before','before',True),('native_visits_after_total','after',False)]:
        i,c=entries[key,'native'];v=c['units']/docs[key]['timed_rc_pauses'] if average else c['units']
        frag(name,record(name,v,[source(key,f'/all_contributors/{i}/units'),source(key,'/timed_rc_pauses')],'units / pauses' if average else 'units',2 if average else 'integer'),[name])
    v=sum(entries['before',x][1]['mean_cpu_ns_per_rc'] for x in ('native','image'))/1e6
    frag('repeated_scans_before_ms',record('repeated_scans_before_ms',v,[source('before','/all_contributors')],'sum(native_owner_rescan,image-root mean CPU ns/RC) / 1e6',3),['repeated_scans_before_ms'])
    hist={(c['workload'],c['heap_ratio'],c['collector']):(i,c) for i,c in enumerate(docs['historical']['cells'])}
    ids=[];rows=['| LXR workload/cap | Historical wall s | Final wall s | Historical GC CPU % | Final GC CPU % | Historical RSS MiB | Final RSS MiB |','|---|---:|---:|---:|---:|---:|---:|']
    for ci,c in enumerate(camp['cells']):
        hi,h=hist[c['workload'],c['heap_ratio'],c['collector']]
        if c['collector']!='LXR' or h['passed']!=h['expected'] or c['passed']!=c['expected']:continue
        vals=[]
        for field,scale in [('wall_seconds',1),('gc_cpu_share',.01),('peak_rss_kib',1024)]:
            for key,i,row in [('historical',hi,h),('campaign',ci,c)]:
                vals.append(cellval(f'historical.{ci}.{key}.{field}',row['metrics'][field]['median']/scale,key,f'/cells/{i}/metrics/{field}/median',f'value / {scale}'))
        cap=cellval(f'historical.{ci}.cap',c['heap_ratio'],'campaign',f'/cells/{ci}/heap_ratio',style=None)
        rows.append(f'| {c["workload"]}, {cap}× | '+' | '.join(vals)+' |')
    frag('historical_table','\n'.join(rows),ids)

    ids=[];rows=['| Pre-correction diagnostic workload | Immix data pages | Immix metadata pages | Unused forwarding-pointer charge pages | Available pages |','|---|---:|---:|---:|---:|']
    for i,r in enumerate(docs['pre_oom']['rows']):
        si=next(i for i,s in enumerate(r['spaces']) if s['name']=='immix');s=r['spaces'][si];vals=[]
        for name,v,ptr in [('data',s['data_reserved_pages'],f'/spaces/{si}/data_reserved_pages'),('meta',s['metadata_charged_pages'],f'/spaces/{si}/metadata_charged_pages'),('unused',r['expected_pointer_only_charge_reduction_at_observed_state']['removed_metadata_pages'],'/expected_pointer_only_charge_reduction_at_observed_state/removed_metadata_pages'),('available',r['heap_pages']['available_pages'],'/heap_pages/available_pages')]:
            vals.append(cellval(f'pre_oom.{i}.{name}',v,'pre_oom',f'/rows/{i}'+ptr,style='integer'))
        rows.append('| '+r['shape']+' | '+' | '.join(vals)+' |')
    frag('pre_capacity_table','\n'.join(rows),ids)
    text='\n'.join(docs['post_oom']['supported_immediate_failure_interpretation'])
    match=re.search(r'is(\d+)KiB/(\d+)pages',text)
    assert match
    for name,value in zip(('block_kib','block_pages'),map(int,match.groups())):
        frag(name,record(name,value,[source('post_oom','/supported_immediate_failure_interpretation')],'parse configured Immix block size from saved diagnosis','integer'),[name])
    assert int(match[1])*1024==int(match[2])*docs['post_oom']['page_bytes']
    sweep=docs['minimum'];assert sweep['status']=='complete'
    attempts=[r for p in sweep['probes'] for r in p['runs']]
    for name,value,expr in [
        ('minimum_seeds',len(sweep['seeds']),'len(seeds)'),
        ('minimum_attempts',len(attempts),'sum(len(probe.runs)) including explicitly reused attempts'),
        ('minimum_caps',len(sweep['probes']),'len(probes)'),
        ('minimum_passes',sum(r['passed'] for r in attempts),'count(passed)'),
        ('minimum_ooms',sum(r['oom'] for r in attempts),'count(oom)'),
    ]:frag(name,record(name,value,[source('minimum','/probes'),source('minimum','/seeds')],expr,'integer'),[name])
    scalar('minimum_resolution','minimum','/quantum_bytes','integer')
    ids=[];rows=['| Workload | Smallest all-seed completing bytes | Cap/basis | Adjacent lower bytes | Cap/basis | Lower-cap completed |','|---|---:|---:|---:|---:|---:|']
    for work,r in sweep['results'].items():
        assert r['status']=='adjacent_empirical_bracket'
        vals=[]
        for field,style in [('minimum_tested_bytes','integer'),('minimum_tested_ratio',6),('adjacent_noncompleting_bytes','integer'),('adjacent_noncompleting_ratio',6)]:
            vals.append(cellval(f'minimum.{work}.{field}',r[field],'minimum','/results/'+work+'/'+field,style=style))
        pi,probe=next((i,p) for i,p in enumerate(sweep['probes']) if p['workload']==work and p['heap_bytes']==r['adjacent_noncompleting_bytes'])
        n=cellval(f'minimum.{work}.lowerpasses',probe['passes'],'minimum',f'/probes/{pi}/passes',style='integer')
        rows.append(f'| {work} | {vals[0]} | {vals[1]}× | {vals[2]} | {vals[3]}× | {n}/{fragments["minimum_seeds"]} |')
    frag('minimum_table','\n'.join(rows),ids+['minimum_seeds'])

    aliases={'cite_lxr':'zhao2022lxr','cite_immix':'blackburn2008immix','cite_art_binding':'sareen_mmtk_art','cite_mobile_energy':'sareen2026energy','cite_mobile_method':'sareen2024mobile','cite_mmtk_status':'mmtk_status','cite_lxr_artifact':'lxr2022artifact','cite_rc_lineage':'levanoni2001rc','cite_art_debug':'aosp_gc_debug','cite_art_types':'aosp_collector_types','cite_productization':'zhao2025productization','cite_porting':'mmtk_porting_nogc'}
    refs={e['key']:(i,e) for i,e in enumerate(docs['related']['entries'])}
    for alias,key in aliases.items():
        i,e=refs[key];label=e['title']+(f" ({e['year']})" if e['year'] is not None else '')
        frag(alias,f'[{label}]({e["url"]})',sources=[source('related',f'/entries/{i}')],kind='verified bibliography')
    bibliography=[]
    for e in docs['related']['entries']:
        year=f" ({e['year']})" if e['year'] is not None else ''
        bibliography.append(f"- {'; '.join(e['authors'])}{year}. [{e['title']}]({e['url']}). {e['source_kind']}.")
    frag('bibliography','\n'.join(bibliography),sources=[source('related','/entries')],kind='verified bibliography')
    frag('artifact_status','Release packaging, source lineage, licence scope, excluded generated binaries, and any remaining rebuild limitations are documented in ../REPRODUCING.txt, ../LICENSE-REVIEW.txt and ../RELEASE-INVENTORY.json. This is a prepared local release candidate; no public upload or independent clean rebuild is asserted.',kind='artifact metadata')
    evidence=[]
    for key in inputs:
        evidence.append(f'- {key}: {files[key]["path"]}')
    evidence.append('- historical: '+files['historical']['path'])
    evidence.append('- verified bibliography: related-work.json')
    frag('evidence_map','\n'.join(evidence),sources=[source(k) for k in inputs]+[source('historical'),source('related')],kind='artifact identifiers')

    def render(template_path):
        template=template_path.read_text()
        assert not re.search(r'\d',TOKEN.sub('',template)),f'literal numeric prose in {template_path.name}'
        text=[];spans=[];pos=0;length=0
        for match in TOKEN.finditer(template):
            literal=template[pos:match.start()];text.append(literal);length+=len(literal)
            name=match[1];assert name in fragments,'unknown placeholder '+name
            value=fragments[name];start=length;text.append(value);length+=len(value)
            spans.append({'start':start,'end':length,'fragment':name});pos=match.end()
        text.append(template[pos:]);result=''.join(text);assert not TOKEN.search(result)
        tokens=[]
        for match in NUMBER.finditer(result):
            containing=[s for s in spans if s['start']<=match.start() and match.end()<=s['end']]
            assert len(containing)==1,('unattributed numeric token',match.group(),match.start())
            tokens.append({'text':match.group(),'start':match.start(),'end':match.end(),'fragment':containing[0]['fragment']})
        return result,spans,tokens

    abstract,aspan,atokens=render(here/'abstract.template.txt')
    frag('abstract',abstract.strip(),fact_names=sorted(set(n for s in aspan for n in fragment_meta[s['fragment']]['facts'])),kind='generated abstract')
    paper,pspan,ptokens=render(here/'paper.template.txt')
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'paper-draft.txt').write_text(paper)
    (args.output/'abstract.txt').write_text(abstract)
    (args.output/'outline.txt').write_text((here/'outline.txt').read_text())
    provenance={'method':'All numeric output is introduced by recorded fragments; empirical scalar/table values trace to saved JSON records. Unit conversions and count aggregations are explicit. Bibliographic years/identifiers come from verified reference records. Original protocol wording is verbatim.',
        'input_files':files,'facts':facts,'fragments':fragment_meta,
        'numeric_tokens':{'paper':ptokens,'abstract':atokens},
        'output_sha256':{'paper-draft.txt':sha(paper.encode()),'abstract.txt':sha(abstract.encode())},
        'templates_sha256':{n:sha((here/n).read_bytes()) for n in ('paper.template.txt','abstract.template.txt','outline.txt')},
        'generator_sha256':sha(Path(__file__).read_bytes())}
    (args.output/'numeric-provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
    print(json.dumps({'paper':str(args.output/'paper-draft.txt'),'abstract':str(args.output/'abstract.txt'),'quantitative_facts':len(facts),'numeric_tokens':len(ptokens),'numeric_template_literals':False,'collector_executed':False}))

if __name__=='__main__':main()
