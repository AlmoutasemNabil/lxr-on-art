"""After a completed native build, emit the compatible diagnostic-harness receipt."""
import argparse,hashlib,json
from pathlib import Path
P=Path(__file__).resolve().parent
a=argparse.ArgumentParser();a.add_argument('--build-receipt',type=Path,required=True);a.add_argument('--release-rust-receipt',type=Path,required=True);a.add_argument('--output',type=Path,required=True);args=a.parse_args()
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
b=json.loads(args.build_receipt.read_text());r=json.loads(args.release_rust_receipt.read_text())
assert b['status']=='built' and r['profile']=='release'
assert b['rust_archive_sha256']==r['archive_sha256']==sha(r['archive_path'])
assert r['abi_upcalls_size']==200 and r['abi_native_owner_kind_offset']==192
for item in b['artifacts'].values():assert sha(item['host_path'])==item['sha256']
for name,want in b['changed_native_sources'].items():assert sha(Path(b['art_host'])/name)==want
header=(Path(b['art_host'])/'tools/mmtk-headless-prebuilt/include/mmtk.h').read_text()
assert 'MMTK_HEADLESS_ABI_VERSION = 10' in header and 'MMTK_HEADLESS_RESTRICTED_JIT_ABI_VERSION = 11' in header
collector=next(v for k,v in b['artifacts'].items() if k.endswith('/libmmtk_art_headless_host.so'))
result={'status':'built','art_host':b['art_host'],'output_host':b['output_host'],'artifacts':{k:v for k,v in b['artifacts'].items() if k!=collector['path']},'collector':collector,'concurrent_enabled':True,'sanity_enabled':r['sanity_enabled'],'lxr_audit':r['audit_enabled'],'rust_features':r['features'],'rust_source_manifest_sha256':r['source_manifest_sha256'],'native_build_receipt':str(args.build_receipt.resolve()),'native_build_receipt_sha256':sha(args.build_receipt),'release_rust_receipt_sha256':sha(args.release_rust_receipt),'metadata_change_applied':r['metadata_change_applied'],'abi_versions':[10,11],'abi_upcalls_size':200,'abi_native_owner_kind_offset':192}
with args.output.open('x') as f:f.write(json.dumps(result,indent=2)+'\n')
print(args.output)
