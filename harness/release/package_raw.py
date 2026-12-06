#!/usr/bin/env python3
"""Package scrubbed raw logs for a later deposit; never upload.
SPDX-License-Identifier: Apache-2.0
"""
import argparse,gzip,hashlib,json,tarfile
from pathlib import Path,PurePosixPath
ROOT=Path(__file__).resolve().parents[2]
def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
 return h.hexdigest()
def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--staging',type=Path,required=True)
 p.add_argument('--output',type=Path,required=True)
 args=p.parse_args()
 manifest=ROOT/'results/raw-log-manifest.json'
 rows=json.loads(manifest.read_text())['files']
 expected={r['destination']:r for r in rows}
 assert len(expected)==len(rows)
 assert not args.output.exists(),'Refuse to overwrite an existing archive'
 with args.output.open('xb') as output:
  with gzip.GzipFile(fileobj=output,mode='wb',filename='',mtime=0,compresslevel=1) as gz:
   with tarfile.open(fileobj=gz,mode='w|') as tar:
    for i,(name,row) in enumerate(sorted(expected.items())):
     rel=PurePosixPath(name);assert not rel.is_absolute() and '..' not in rel.parts
     path=args.staging/name;assert path.is_file() and not path.is_symlink()
     assert path.stat().st_size==row['bytes'] and digest(path)==row['released_sha256'],name
     info=tar.gettarinfo(str(path),arcname=name)
     info.uid=info.gid=0;info.uname=info.gname='';info.mtime=0;info.pax_headers={};info.mode=0o644
     with path.open('rb') as f:tar.addfile(info,f)
     if i and i%400==0:print(json.dumps({'packed_files':i}),flush=True)
 seen=set()
 with tarfile.open(args.output,'r|gz') as tar:
  for member in tar:
   assert member.isfile() and member.name in expected and member.name not in seen
   row=expected[member.name];assert member.size==row['bytes']
   h=hashlib.sha256();f=tar.extractfile(member)
   for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
   assert h.hexdigest()==row['released_sha256'];seen.add(member.name)
 assert seen==set(expected)
 receipt={'status':'verified-local-archive-not-uploaded','archive':args.output.name,
  'bytes':args.output.stat().st_size,'sha256':digest(args.output),'files':len(rows),
  'uncompressed_bytes':sum(r['bytes'] for r in rows),'manifest_sha256':digest(manifest),
  'verification':'Every archived file hashed and compared; safe relative names; normalized ownership/timestamps; no extraction or upload.'}
 (ROOT/'docs/provenance/raw-archive.json').write_text(json.dumps(receipt,indent=2)+'\n')
 args.output.with_suffix(args.output.suffix+'.sha256').write_text(receipt['sha256']+'  '+args.output.name+'\n')
 print(json.dumps(receipt),flush=True)
if __name__=='__main__':main()
