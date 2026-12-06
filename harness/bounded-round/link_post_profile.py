"""Pinned-container link using fresh Soong response inputs; never modify native DSO."""
import argparse,hashlib,json,shlex,subprocess
from pathlib import Path
a=argparse.ArgumentParser();a.add_argument('--native-receipt',type=Path,required=True);a.add_argument('--rust-receipt',type=Path,required=True);a.add_argument('--output-dir',type=Path,required=True);a.add_argument('--purpose',choices=['profiling'],required=True);args=a.parse_args()
P=Path('/round');O=Path('/baseline')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(path,value):Path(path).write_text(json.dumps(value,indent=2)+'\n')
n=json.loads(args.native_receipt.read_text());r=json.loads(args.rust_receipt.read_text());assert n['status']=='built'
assert r['abi_upcalls_size']==n['abi_upcalls_size']==200 and r['abi_native_owner_kind_offset']==192
features=set(r['features']);assert {'headless_host_trial','headless_concurrent'}<=features
if args.purpose=='diagnostic':assert r['audit_enabled'] and r['sanity_enabled'] and r['oom_diagnostics_compiled']
if args.purpose=='sanity':assert r['sanity_enabled']
if args.purpose=='profiling':
 assert not r['audit_enabled'] and not r['sanity_enabled'] and not r['oom_diagnostics_compiled'] and r['detail_compiled']
 assert features=={'headless_host_trial','headless_concurrent','headless_measurement_detail'}
 assert r['metadata_change_applied'] and n['abi_versions']==[10,11]
 assert 'lxr-bounded-round-20261123' in n['art_host'] and 'lxr-bounded-round-20261123' in n['output_host'], 'fresh candidate native required'
archive=Path(r['archive_container_path']);assert sha(archive)==r['archive_sha256']
inputs=[*n['artifacts'].values(),n['collector']]
for item in inputs:assert sha(item['path'])==item['sha256']
command=O/'collector-link-command-v1.log';lines=command.read_text().splitlines();assert len(lines)==1
argv=shlex.split(lines[0]);response=[(i,Path(x[1:])) for i,x in enumerate(argv) if x.startswith('@')];assert len(response)==1
index,original=response[0];text=original.read_text();old='art/tools/mmtk-headless-prebuilt/lib/libmmtk_art_headless_host.a';assert text.count(old)==1
args.output_dir.mkdir(parents=True,exist_ok=False);rsp=args.output_dir/'collector.rsp';rsp.write_text(text.replace(old,str(archive)));argv[index]='@'+str(rsp)
output=args.output_dir/'libmmtk_art_headless_host.so';argv[argv.index('-o')+1]=str(output)
save(args.output_dir/'link-protocol.json',{'argv':argv,'fresh_response_path':str(original),'fresh_response_sha256':sha(original),'command_template_sha256':sha(command),'archive_sha256':r['archive_sha256'],'native_receipt_sha256':sha(args.native_receipt),'rust_receipt_sha256':sha(args.rust_receipt),'purpose':args.purpose,'detail_compiled':True,'scope':'diagnostic_post_change_profile_only'})
subprocess.run(argv,cwd='/src',check=True)
readelf='/src/prebuilts/clang/host/linux-x86/clang-r547379/bin/llvm-readelf';dynamic=subprocess.check_output([readelf,'-d',str(output)],text=True);(args.output_dir/'dynamic.txt').write_text(dynamic);assert 'Library soname: [libmmtk_art_headless_host.so]' in dynamic
wrapper=args.output_dir/'launch.sh';wrapper.write_text('#!/bin/sh\nexport LD_LIBRARY_PATH='+shlex.quote(str(args.output_dir))+':"${LD_LIBRARY_PATH}"\nexec "$@"\n');wrapper.chmod(0o755)
for item in inputs:assert sha(item['path'])==item['sha256']
result={'status':'linked','profile':r['profile'],'path':str(output),'sha256':sha(output),'wrapper':str(wrapper),'wrapper_sha256':sha(wrapper),'archive_sha256':r['archive_sha256'],'rust_receipt_sha256':sha(args.rust_receipt),'rust_features':r['features'],'sanity_enabled':r['sanity_enabled'],'audit_enabled':r['audit_enabled'],'oom_diagnostics_compiled':r.get('oom_diagnostics_compiled',False),'metadata_change_applied':r['metadata_change_applied'],'source_manifest_sha256':r['source_manifest_sha256'],'base_native_receipt_sha256':sha(args.native_receipt),'native_build_receipt_sha256':n['native_build_receipt_sha256'],'abi_versions':[10,11],'abi_upcalls_size':200,'abi_native_owner_kind_offset':192,'purpose':args.purpose,'detail_compiled':True,'scope':'diagnostic_post_change_profile_only'}
save(args.output_dir/'receipt.json',result);print(json.dumps(result),flush=True)
