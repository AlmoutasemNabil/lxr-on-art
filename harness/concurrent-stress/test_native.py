import sys,json
import runner as r
phase,label=sys.argv[1:3]
jobs=[]
if phase=='proof':
 for variant in ['debug','release']:
  for case in ['allocation_pressure','small_allocation_pressure','acyclic','cycle','weak_reference','jni_weak']:
   name=f'{label}-{variant}-{case}'
   jobs.append((name,['python3','/record/run_rc_cases.py',variant,case,name],360))
elif phase=='compiled':
 for variant in ['debug','release']:
  for mode in ['stock','conservative','optimized','inline']:
   name=f'{label}-{variant}-{mode}'
   jobs.append((name,['env','ART_ARC_BOOT_IMAGES=boot-images-v4','ART_ARC_CASE_FAST_LOG='+('1' if mode=='inline' else '0'),'python3','/record/run_cases.py',variant,'optimized' if mode=='inline' else mode,name],360))
elif phase=='compiled-rc':
 for variant in ['debug','release']:
  for mode in ['conservative','optimized','inline']:
   name=f'{label}-{variant}-{mode}'
   jobs.append((name,['env','ART_ARC_BOOT_IMAGES=boot-images-v4','ART_LXR_TEST_RC_PRESSURE=1','ART_ARC_CASE_FAST_LOG='+('1' if mode=='inline' else '0'),'python3','/record/run_cases.py',variant,'optimized' if mode=='inline' else mode,name],360))
elif phase=='regression':
 jobs=[(label,['env','ART_LXR_TEST_INTERLEAVE_RC=1','python3','/record/regression_container.py',label],1200)]
elif phase=='negative':
 jobs=[(label,['python3','/record/negative_cases.py',label],480)]
else:raise ValueError(phase)
for name,argv,seconds in jobs:
 if (r.O/(name+'.json')).exists():
  old=json.loads((r.O/(name+'.json')).read_text());assert old.get('exit_code')==0,'unresolved failed or running label '+name
  continue
 r.run(name,argv,seconds=seconds,images='boot-images-v4')
r.save(r.O/(label+'-summary.json'),{'scope':'correctness_only','phase':phase,'status':'passed','jobs':[x[0] for x in jobs]})
