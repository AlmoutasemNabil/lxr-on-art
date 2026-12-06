"""Create and verify a local source/evidence export; never publish it."""
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import tarfile
from pathlib import Path
import runner as r

O = r.O
E = Path(r.C['root'])/'experimental/lxr-concurrent-phase1'
backup = Path('<USER_HOME><PROJECT_WORKSPACE>/checkpoints/AndroidARC-lxr-concurrent-phase1-20261114-7wfxhngl.tar.gz')
assert not E.exists() and not backup.exists(), 'Refuse to overwrite a checkpoint'
assert json.loads((O/'compatibility-cm-v5.json').read_text())['status'] == 'passed'
E.mkdir()
(E/'sources').mkdir()
(E/'evidence').mkdir()

def copy(source, target):
    assert not source.is_symlink(), source
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    assert r.sha(source) == r.sha(target), target

# Full frozen source trees, without build caches.
for source, target in [('core-cm-staging','core'), ('rust-cm-staging','rust')]:
    for path in sorted((O/source).rglob('*')):
        if path.is_file(): copy(path, E/'sources'/target/path.relative_to(O/source))

art = Path(r.C['art'])
base = '61e75eda6204e29d0bfff72c3cf12b921d1fd041'
head = '8869db5bd8f4aa16a97cc0be1b993cc663e44372'
pathspec = ['--', '.', ':(exclude)tools/mmtk-headless-prebuilt/lib/libmmtk_art_headless_host.a']
patch = subprocess.check_output(['git','diff','--binary',base,head,*pathspec],cwd=art)
assert patch and b'GIT binary patch' not in patch
(E/'sources/art-concurrent.patch').write_bytes(patch)
subprocess.run(['git','apply','--reverse','--check','-'],cwd=art,input=patch,check=True)

allowed = {'.json','.jsonl','.log','.stdout','.stderr','.txt','.py','.patch','.md',
           '.java','.cc','.h','.inc','.dex','.class','.bin','.sh','.toml','.lock',
           '.yaml','.yml','.map','.xml','.csv','.s','.oatdump'}
small_folders = {'cm-classes-v1','cm-classes-v2','cm-dex-v1','cm-dex-v2',
    'cm-fixture-v1','cm-fixture-v2','cm-fixture-staging','cm-reference-staging',
    'regression-inputs','dex','rc-dex-v3','rc-dex-v5','native-cm-staging','native-cm-v2',
    'validator-selftest-v1','validator-selftest-v2'}
run_prefixes = ('cm-compat-','cm-diagnostic-','cm-cycle-','cm-reference-debug-',
                'cm-reference-release-','split-compat-','split-diagnostic-')
excluded = []
for child in sorted(O.iterdir()):
    if child.is_file():
        if child.suffix in allowed and child.name != 'checkpoint-export.json':
            copy(child,E/'evidence'/child.name)
    elif child.name in small_folders or child.name.startswith(run_prefixes):
        for path in sorted(child.rglob('*')):
            if not path.is_file() or '__pycache__' in path.parts: continue
            if path.suffix in allowed:
                assert path.stat().st_size < 20_000_000, path
                copy(path,E/'evidence'/path.relative_to(O))
            else: excluded.append(str(path.relative_to(O)))

# Boot-image recipes/manifests, not generated images; commands retain original locations.
for path in sorted((O/'boot-images-v4').rglob('*')):
    if path.is_file() and 'generated' not in path.relative_to(O/'boot-images-v4').parts:
        copy(path,E/'evidence'/path.relative_to(O))

toolsroot = Path(r.C['root'])/'tools'
for path in sorted(toolsroot.rglob('*')):
    if path.is_file() and '__pycache__' not in path.parts and path.suffix in allowed:
        assert path.stat().st_size < 5_000_000, path
        copy(path,E/'tools'/path.relative_to(toolsroot))

reproduce = '''This is the local Phase 1 correctness checkpoint, not a standalone Android OS or a performance artifact.

Prerequisite: the sibling lxr-rc-audit export (and its pinned AOSP dependencies) at ART tree 61e75eda6204e29d0bfff72c3cf12b921d1fd041. Apply sources/art-concurrent.patch. The resulting full ART tree is 8869db5bd8f4aa16a97cc0be1b993cc663e44372 when the separately rebuilt archive is installed. Rebuild the archive from sources/core and sources/rust; do not reuse the earlier stopped-only archive. The original layout names are core-cm-staging and rust-cm-staging; Cargo manifests and scripts retain those relative paths. Restore these names or adjust paths in a new working directory.

Pinned Docker image and host/container mount paths are in evidence/config.json. The image is sha256:2ff005964157cdcd391c3103fc57ac6fa5e87ec05d42f4fe4d0dfff36f468aa7. Existing AOSP build prerequisites and boot-images-v4 are required. Generated boot images, native binaries, and Cargo caches are not in this archive. Their hashes and preserved locations are in evidence. Historical snapshots remain in the original results directory; this package includes final source plus historical manifests/logs, not every intermediate source tree.

The recorded final source/test/build sequence is run_core_cm_tests.py (v15), test_rust_cm_stage_v7.py, then build_native_cm.py --rust-version cm-stage-v7 --core-version v15-reviewed --native-version v4 --label cm-v5. Features include headless_host_trial, headless_concurrent, headless_audit, with default features disabled. Native compiler and runtime targets must all use the same archive. Native build and binary-hash receipts are authoritative. All commands were run for correctness only.

Cycle Java uses cm-fixture-v2/RcConcurrentFixture.java and cm-dex-v2/classes.dex, with run_cm_cycle_v2.py and validate_cm_cycle.py. Reference runs labeled v2-native use fixture artifact v3, run_cm_references_v3.py and validate_reference_v2.py. Its Java/D8 tool paths and hashes are in cm-reference-staging/reference-java-v3/toolchain.json. Both debug and release were run.

The final compatibility/diagnostic suite is test_audit_matrix.py cm-compat-v5 followed by run_audit_cases.py --prefix cm-diagnostic-v5 inside the recorded container mounts. verify_phase1_final.py checks receipts, actual process results and all seven native artifact hashes. Use new run labels and output paths on reproduction: immutable receipts deliberately reject overwriting. Existing commands/configs retain original absolute paths for auditability; port those paths in a new copy, not the frozen evidence.

Sources/art-concurrent.patch passed git apply --reverse --check against the final source tree before export. MANIFEST.json records every packaged file except itself. The tar archive was reopened and each file checked against the manifest. The sibling prerequisite export and its separate backup are required for the earlier mutation logs. Nothing has been uploaded or submitted upstream.
'''
(E/'REPRODUCING.md').write_text(reproduce)
report=(O/'REPORT.md').read_text()

def remap(match, prefix):
    label,url=match.groups()
    if url=='../lxr-rc-audit-k7z4z8bi/REPORT.md':
        url=('../' if prefix else '../../')+'lxr-rc-audit/evidence/REPORT.md'
    elif url=='../../experimental/lxr-rc-audit/README.md':
        url=('../' if prefix else '../../')+'lxr-rc-audit/README.md'
    elif not url.startswith(('/', 'https:', 'http:', '#')):
        url=prefix+url
    return '['+label+']('+url+')'

(E/'README.md').write_text(re.sub(r'\[([^\]]+)\]\(([^)]+)\)',lambda m:remap(m,'evidence/'),report))
(E/'evidence/REPORT.md').write_text(re.sub(r'\[([^\]]+)\]\(([^)]+)\)',lambda m:remap(m,''),report))
r.save(E/'EXPORT_SCOPE.json',{'source_results':str(O),'art_base_tree':base,'art_final_tree':head,
    'source_only_art_delta':True,'native_archive_excluded':True,'large_caches_excluded':True,
    'nonselected_run_artifacts':excluded,'previous_audit_export':str(E.parent/'lxr-rc-audit'),
    'scope':'restricted correctness only; open gaps in report; stop before Phase2'})
manifest={str(path.relative_to(E)):r.sha(path) for path in sorted(E.rglob('*')) if path.is_file()}
r.save(E/'MANIFEST.json',manifest)
for relative,want in manifest.items(): assert r.sha(E/relative)==want,relative
backup.parent.mkdir(parents=True,exist_ok=True)
with tarfile.open(backup,'w:gz') as archive: archive.add(E,arcname=E.name)
with tarfile.open(backup,'r:gz') as archive:
    members={m.name:m for m in archive.getmembers() if m.isfile()}
    assert len(members)==len(manifest)+1
    for relative,want in {**manifest,'MANIFEST.json':r.sha(E/'MANIFEST.json')}.items():
        data=archive.extractfile(members[E.name+'/'+relative]).read()
        assert hashlib.sha256(data).hexdigest()==want,relative
r.save(O/'checkpoint-export.json',{'status':'verified','export':str(E),'backup':str(backup),
    'files_including_manifest':len(manifest)+1,'archive_bytes':backup.stat().st_size,
    'archive_sha256':r.sha(backup),'art_patch_reverse_check':'passed',
    'manifest_all_files_verified':True,'tar_all_files_verified':True,
    'completed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})
print((O/'checkpoint-export.json').read_text())
