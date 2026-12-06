import subprocess,json,datetime,pathlib,sys
p=pathlib.Path('/record')
for name,script,limit in [('smoke','smoke-container.sh',60),('cmc-probe','cmc-probe-container.sh',30)]:
 r={'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'command':['timeout','--kill-after=5s',str(limit)+'s','bash',str(p/script)]}
 with(p/(name+'.stdout')).open('wb') as o,(p/(name+'.stderr')).open('wb') as e:
  r['exit_code']=subprocess.run(r['command'],stdout=o,stderr=e).returncode
 r['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
 r['imageless_fallback']='Attempting to fall back to imageless running' in (p/(name+'.stderr')).read_text(errors='replace')
 (p/(name+'-result.json')).write_text(json.dumps(r,indent=2)+'\n')
 print(json.dumps(r),flush=True)
 if name=='smoke' and (r['exit_code'] or r['imageless_fallback']):sys.exit(1)
