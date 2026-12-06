"""Freeze Java inputs before compiling them; each output label is immutable."""
import argparse
import json
import shutil
import struct
import subprocess
from pathlib import Path
import runner as r

p=argparse.ArgumentParser();p.add_argument('label');args=p.parse_args()
O=r.O; source=O/'fixtures-stress-v1';out=O/args.label
out.mkdir();(out/'sources').mkdir();(out/'classes').mkdir();(out/'dex').mkdir()
inputs={f.name:r.sha(f) for f in sorted(source.glob('*.java'))}
for name in inputs:shutil.copy2(source/name,out/'sources'/name)
r.save(out/'source-manifest.json',inputs)
jdk=Path('<ANDROID_STUDIO>/Contents/jbr/Contents/Home/bin')
d8=Path(r.C['output'])/'host/linux-x86/framework/d8.jar'
commands=[[str(jdk/'javac'),'--release','11','-Xlint:all','-d',str(out/'classes'),
           *map(str,sorted((out/'sources').glob('*.java')))]]
r.save(out/'toolchain.json',{'java':str(jdk/'java'),'javac':str(jdk/'javac'),
    'd8':str(d8),'d8_sha256':r.sha(d8),'driver_sha256':r.sha(__file__)})
try:
    with (out/'build.log').open('x') as log:
        subprocess.run(commands[0],stdout=log,stderr=subprocess.STDOUT,check=True)
        commands.append([str(jdk/'java'),'-cp',str(d8),'com.android.tools.r8.D8',
            '--min-api','28','--output',str(out/'dex'),
            *map(str,sorted((out/'classes').glob('*.class')))])
        subprocess.run(commands[-1],stdout=log,stderr=subprocess.STDOUT,check=True)
    for name,want in inputs.items():assert r.sha(out/'sources'/name)==want,name
    dex=out/'dex/classes.dex'
    r.save(out/'receipt.json',{'status':'built_unrun','label':args.label,'commands':commands,
        'manifest_sha256':r.sha(out/'source-manifest.json'),'dex_sha256':r.sha(dex),
        'dex_checksum':struct.unpack_from('<I',dex.read_bytes(),8)[0],
        'artifacts':{str(f.relative_to(out)):r.sha(f) for folder in ['classes','dex']
                     for f in (out/folder).iterdir() if f.is_file()}})
    print('BUILT',args.label,flush=True)
except BaseException as error:
    r.failure(args.label,repr(error));raise
