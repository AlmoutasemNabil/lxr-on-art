#!/usr/bin/env python3
"""Verify exact source patch reconstruction without changing working trees.
SPDX-License-Identifier: Apache-2.0
"""
import argparse,json,os,subprocess,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser(description=__doc__)
for name in ('art','mmtk-core','mmtk-art'):p.add_argument('--'+name,type=Path,required=True)
args=vars(p.parse_args())
manifest=json.loads((root/'docs/provenance/patches.json').read_text())
for component in manifest['components']:
 repo=args[component['name'].replace('-','_')]
 with tempfile.TemporaryDirectory(prefix='lxr-patch-check-') as temporary:
  env=os.environ.copy();env['GIT_INDEX_FILE']=str(Path(temporary)/'index')
  def git(*command):
   return subprocess.check_output(['git','-C',str(repo),*command],env=env,text=True).strip()
  git('read-tree',component['upstream_commit'])
  for patch in component['patches']:
   git('apply','--cached','--check','--unidiff-zero',str(root/patch['path']))
   git('apply','--cached','--unidiff-zero',str(root/patch['path']))
   assert git('write-tree')==patch['result_tree'],patch['path']
  print(component['name']+': passed')
