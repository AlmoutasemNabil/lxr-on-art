"""Build the small tracing-retention correction in an APFS-cloned output tree."""
import copy, datetime, hashlib, json, shutil, subprocess, time
from pathlib import Path
D = Path(__file__).resolve().parent; O = D.parent
fix = json.loads((D / 'system-weak-fix-protocol.json').read_text())
A = Path(fix['candidate_art']); B = Path(fix['candidate_output'])
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
assert (B / 'combined-module_x86_64-build-art-host.ninja').exists(), 'clone not finished'
assert not (D / 'native-fix-v2-build.json').exists()
files = {}
for source in (D / 'native-fix-v2').rglob('*'):
    if source.is_file():
        name = str(source.relative_to(D / 'native-fix-v2'))
        shutil.copy2(source, A / name); files[name] = sha(source)
original = json.loads((O / 'native-build-stress-v4.json').read_text())['argv']
cmd = []
config = json.loads((O / 'config.json').read_text())
for part in original:
    part = part.replace('src=' + config['art'] + ',', 'src=' + str(A) + ',')
    part = part.replace('src=' + config['output'] + ',', 'src=' + str(B) + ',')
    if part == O.name + '-native-build-stress-v4': part = O.name + '-native-reference-fix-v2'
    cmd.append(part)
row = {'status':'running','argv':cmd,'changed_sources':files,'started_ns':time.time_ns(),
       'baseline_native_receipt_sha256':sha(O / 'build-receipt.json')}
save(D / 'native-fix-v2-build.json',row)
try:
    with (D / 'native-fix-v2-build.log').open('x') as log:
        code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=1860).returncode
    row['exit_code']=code
    assert code==0, 'native build failed'
    base=json.loads((O / 'build-receipt.json').read_text())
    receipt = dict(copy.deepcopy(base), label='closeout-reference-fix-v2', art_host=str(A), output_host=str(B),
                   baseline_native_receipt_sha256=row['baseline_native_receipt_sha256'], changed_sources=files,
                   patch_sha256=sha(D / 'retained-reference-fix-v2.patch'))
    receipt.pop('tree',None)
    receipt['baseline_tree']=base['tree']
    receipt['baseline_native_manifest_sha256']=receipt.pop('native_manifest_sha256')
    receipt['driver_sha256']=sha(__file__)
    for item in [*receipt['artifacts'].values(), receipt['collector']]:
        item['sha256']=sha(B / item['path'].removeprefix(config['container_output']+'/'))
    assert receipt['collector']['sha256']==base['collector']['sha256'], 'Rust collector unexpectedly changed'
    for name,want in files.items():assert sha(A/name)==want
    save(D / 'native-fix-v2-receipt.json',receipt)
    row['status']='passed'
except BaseException as error:
    row.update(status='failed',error=repr(error))
    with (O / 'failures.jsonl').open('a') as f:
        f.write(json.dumps({'id':'CLOSEOUT-NATIVE-FIX-BUILD-V1','category':'native_build','status':'open',
             'summary':repr(error),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
    raise
finally:
    row['ended_ns']=time.time_ns();save(D/'native-fix-v2-build.json',row)
print('Native reference correction built',flush=True)
