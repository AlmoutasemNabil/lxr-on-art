"""Link a second collector profile using the exact Soong linker invocation.

Runs inside the pinned container. Does not replace the native build's DSO.
"""
import argparse,hashlib,json,shlex,subprocess
from pathlib import Path

O=Path('/record');H=Path('/src/out/mmtk-headless-v2/host/linux-x86')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,v):Path(p).write_text(json.dumps(v,indent=2)+'\n')
M=Path('/measurement');R=Path('/round');a=argparse.Namespace(profile='release')
receipt_path=R/'profile-rust-receipt.json';rust=json.loads(receipt_path.read_text())
assert not rust['sanity_enabled'] and not rust['audit_enabled']
assert rust['features']==['headless_host_trial','headless_concurrent','headless_measurement_detail']
assert rust['profile']==a.profile
config=json.loads((O/'config.json').read_text())
archive=R/Path(rust['archive_path']).relative_to('<WORKSPACE>/results/lxr-bounded-round-20261123')
assert sha(archive)==rust['archive_sha256']
native_path=O/'closeout/native-fix-v2-receipt.json';native=json.loads(native_path.read_text())
inputs=[*native['artifacts'].values(),native['collector']]
integrity_path=M/'measurement-v3-inherited-native-integrity.json'
integrity=json.loads(integrity_path.read_text())
assert integrity['native_receipt_sha256']==sha(native_path)
assert integrity['parent_collector_receipt_sha256']==sha(M/'collector-measurement-v2-release/receipt.json')
assert json.loads((M/'collector-measurement-v2-release/receipt.json').read_text())['base_native_receipt_sha256']==sha(native_path)
def check_native_stat():
 for row in integrity['artifacts']:
  st=Path(row['container_path']).stat()
  assert (st.st_size,st.st_mtime_ns)==(row['size'],row['mtime_ns']), 'native artifact stat changed: '+row['container_path']
check_native_stat()
D=R/'collector-profile-release';D.mkdir(parents=True)
command_path=O/'collector-link-command-v1.log'
lines=command_path.read_text().splitlines();assert len(lines)==1
argv=shlex.split(lines[0]);assert argv[0].endswith('/clang++')
response=[(i,s[1:]) for i,s in enumerate(argv) if s.startswith('@')]
assert len(response)==1
index,original_rsp=response[0];rsp_text=Path(original_rsp).read_text()
old_archive='art/tools/mmtk-headless-prebuilt/lib/libmmtk_art_headless_host.a'
assert rsp_text.count(old_archive)==1
rsp=D/'collector.rsp';rsp.write_text(rsp_text.replace(old_archive,str(archive)))
argv[index]='@'+str(rsp);output=D/'libmmtk_art_headless_host.so'
argv[argv.index('-o')+1]=str(output)
save(D/'link-protocol.json',{'argv':argv,'command_sha256':sha(command_path),
    'original_response_sha256':sha(original_rsp),'response_sha256':sha(rsp),
    'archive_sha256':sha(archive),'rust_receipt_sha256':sha(receipt_path),
    'native_receipt_sha256':sha(native_path),'profile':a.profile,
    'native_validation':'inherited_session_v2_hashes_plus_pre_post_stat',
    'inherited_integrity_sha256':sha(integrity_path)})
subprocess.run(argv,cwd='/src',check=True)
readelf='/src/prebuilts/clang/host/linux-x86/clang-r547379/bin/llvm-readelf'
dynamic=subprocess.check_output([readelf,'-d',str(output)],text=True)
(D/'dynamic.txt').write_text(dynamic)
assert 'Library soname: [libmmtk_art_headless_host.so]' in dynamic
wrapper=D/'launch.sh'
wrapper.write_text('#!/bin/sh\nexport LD_LIBRARY_PATH='+shlex.quote(str(D))+':"${LD_LIBRARY_PATH}"\nexec "$@"\n')
wrapper.chmod(0o755)
check_native_stat()
result={'profile':a.profile,'path':str(output),'sha256':sha(output),
    'wrapper':str(wrapper),'wrapper_sha256':sha(wrapper),
    'archive_sha256':sha(archive),'rust_receipt_sha256':sha(receipt_path),
    'rust_features':rust['features'],'sanity_enabled':False,'audit_enabled':False,
    'source_manifest_sha256':rust['source_manifest_sha256'],
    'base_native_receipt_sha256':sha(native_path),'link_protocol_sha256':sha(D/'link-protocol.json')}
save(D/'receipt.json',result)
print(json.dumps(result),flush=True)
