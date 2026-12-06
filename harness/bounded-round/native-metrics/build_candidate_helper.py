"""Run in variant-matched /src ART + output container mounts; no ART edits."""
import hashlib,json,re,shlex,subprocess,sys,time
from pathlib import Path
M=Path('/metrics');variant='lxr';native_path=Path(sys.argv[1]);native=json.loads(native_path.read_text());assert native['status']=='built';out=M/variant;out.mkdir(exist_ok=False)
N=Path('/src/out/mmtk-headless-v2/soong');texts=[(N/'build.module_x86_64.ninja').read_text(),(N/'build.module_x86_64.4.ninja').read_text()]
variables={}
for text in texts:
 text=re.sub(r'\$\n[ \t]*','',text)
 for line in text.splitlines():
  match=re.match(r'^([\w.]+) = (.*)$',line)
  if match:variables[match[1]]=match[2]
def expand(s):
 for _ in range(30):
  t=re.sub(r'\$\{([^}]+)\}',lambda m:variables[m[1]],s)
  if t==s:return t.replace('$ ',' ')
  s=t
 raise ValueError('recursive variable')
source_before=hashlib.sha256((M/'signal_metrics.cc').read_bytes()).hexdigest()
assert source_before==json.loads((M/'source-freeze.json').read_text())['sha256']
getter_before=hashlib.sha256((M/'read_only_getters.cc').read_bytes()).hexdigest()
assert getter_before==json.loads((M/'source-freeze.json').read_text())['getter_sha256']
for item in [*native['artifacts'].values(),native['collector']]:
 assert hashlib.sha256(Path(item['path']).read_bytes()).hexdigest()==item['sha256']
flags=shlex.split(expand(variables['m.libart_headless_smoke_linux_glibc_x86_64_shared.cFlags1']))
compiler=expand('${g.android.soong.cc.config.ClangBin}')+'/clang++'
if variant=='stock':
 # Reuse the clean stock runtime's MS/no-read-barrier config, source mounted separately.
 flags=[x for x in flags if x not in ['-DMMTK_ART_HEADLESS_HOST_TRIAL=1','-DART_USE_CXX_INTERPRETER=1']]
linkflags=[]
for key in ['HostGlobalLldflags','LinuxLldflags','LinuxX8664Lldflags','LinuxGlibcLldflags']:
 linkflags+=shlex.split(expand(variables['g.android.soong.cc.config.'+key]))
argv=[compiler,*flags,*linkflags,'-nostdlib++','-Wno-error','-shared','/metrics/signal_metrics.cc','/metrics/read_only_getters.cc','-o',str(out/'libsignal_metrics.so'),'-L/src/out/mmtk-headless-v2/host/linux-x86/lib64','-lart','-lartbase','-ldexfile','-lbase','-lc++','-ldl','-lpthread','-lm','-lrt','-Wl,--no-undefined',*(['-lmmtk_art_headless_host'] if variant=='lxr' else []),'-Wl,-soname,libsignal_metrics.so']
(out/'compiler-command.json').write_text(json.dumps(argv,indent=2)+'\n')
subprocess.run(argv,cwd='/src',check=True)
assert hashlib.sha256((M/'signal_metrics.cc').read_bytes()).hexdigest()==source_before, 'source changed during compile'
assert hashlib.sha256((M/'read_only_getters.cc').read_bytes()).hexdigest()==getter_before, 'getter source changed during compile'
(out/'receipt.json').write_text(json.dumps({'native_receipt_sha256':hashlib.sha256(native_path.read_bytes()).hexdigest(),'abi_versions':native['abi_versions'],'variant':variant,'getter_source_sha256':hashlib.sha256((M/'read_only_getters.cc').read_bytes()).hexdigest(),'source_sha256':hashlib.sha256((M/'signal_metrics.cc').read_bytes()).hexdigest(),'dso_sha256':hashlib.sha256((out/'libsignal_metrics.so').read_bytes()).hexdigest(),'built_ns':time.time_ns()},indent=2)+'\n')
