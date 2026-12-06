from pathlib import Path
import json,shutil
import runner as r
O=r.O
env=['env','PATH=/work/experimental/lxr-art/toolchain/rust-1.92.0/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
 'CARGO_HOME=/work/experimental/lxr-art/cargo-home','CARGO_TARGET_DIR=/record/rust-target',
 'CARGO_BUILD_JOBS=2','CARGO_NET_OFFLINE=true','CARGO_ENCODED_RUSTFLAGS=-Crelocation-model=pic',
 'CC=/usr/bin/cc','CXX=/usr/bin/c++',
 'GIT_DIR=/work/experimental/lxr-art/upstream/mmtk-core/.git/worktrees/mmtk-core-lxr-atomic-log',
 'GIT_WORK_TREE=/record/core']
source={str(p.relative_to(O)):r.sha(p) for folder in ['core','rust'] for p in (O/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts}
r.save(O/'rust-source-split-v1.json',source)
r.run('rust-contracts-split-v1',env+['cargo','test','--manifest-path','/record/rust/Cargo.toml','--locked','--offline','-p','art-headless-mode-check','-p','art-headless-gate-default-check','--','--test-threads=1'],seconds=1200,rust=True)
r.run('rust-binding-split-v1',env+['cargo','test','--manifest-path','/record/rust/Cargo.toml','--locked','--offline','-p','mmtk-art-headless-host','--features','headless_audit','--lib','--','--test-threads=1'],seconds=1200,rust=True)
r.run('rust-release-split-v1',env+['cargo','build','--manifest-path','/record/rust/Cargo.toml','--release','--locked','--offline','-p','mmtk-art-headless-host','--features','headless_audit'],seconds=1200,rust=True)
for name,h in source.items(): assert r.sha(O/name)==h,name
archive=O/'rust-target/release/libmmtk_art_headless_host.a'
r.save(O/'rust-build-receipt-split-v1.json',{'source_manifest_sha256':r.sha(O/'rust-source-split-v1.json'),'archive_sha256':r.sha(archive),'archive_bytes':archive.stat().st_size,'tests':['rust-contracts-split-v1','rust-binding-split-v1'],'build':'rust-release-split-v1','installed':False})
print('RUST READY',r.sha(archive),flush=True)
