"""Isolated concurrent binding contract, unit, and release build; no ART install."""
import json
import shutil
from pathlib import Path
import runner as r

O = r.O
LABEL = 'cm-stage-v7'
manifest = O / f'rust-source-{LABEL}.json'
protocol = O / f'rust-protocol-{LABEL}.json'
receipt = O / f'rust-build-receipt-{LABEL}.json'
assert not any(p.exists() for p in (manifest, protocol, receipt)), 'versioned CM run already exists'
assert r.sha(O / 'rust-cm-v6-preserved/libmmtk_art_headless_host.a') == 'b73853ca7b0ebe1204b05fb4f362ae66e5c902158575778365b13fc22c759723'
assert r.sha(O / "core-cm-source-manifest-v15.json") == "92e823d6b887523a3c4a872f0c693f76d8dc31ab72a09063e7dd02cc6da243e8"
core_frozen = json.loads((O / 'core-cm-source-manifest-v15.json').read_text())
for name, digest in core_frozen.items():
    assert r.sha(O / 'core-cm-staging' / name) == digest, f'core v15 source mismatch: {name}'
snapshot = O / "cm-v7-source-snapshot"
assert not snapshot.exists(), "v7 source snapshot already exists"
shutil.copytree(O / "core-cm-staging", snapshot / "core")
shutil.copytree(O / "rust-cm-staging", snapshot / "rust")
previous = O / 'cm-v6-source-snapshot/rust'
changed = {str(p.relative_to(O / 'rust-cm-staging')) for p in (O / 'rust-cm-staging').rglob('*')
           if p.is_file() and r.sha(p) != r.sha(previous / p.relative_to(O / 'rust-cm-staging'))}
assert not changed, f'unreviewed Rust binding source changes: {changed}'
prior_core = json.loads((O / 'core-cm-source-manifest-v14.json').read_text())
core_changed = {name for name, digest in core_frozen.items() if prior_core.get(name) != digest}
assert core_changed == {'src/plan/lxr/gc_work/mature_sweeping.rs'}, f'unreviewed core v15 changes: {core_changed}'
sources = {str(p.relative_to(O)): r.sha(p)
           for folder in ('core-cm-staging', 'rust-cm-staging')
           for p in (O / folder).rglob('*') if p.is_file()}
r.save(protocol, {
    'label': LABEL, 'isolated': True, 'live_art_untouched': True,
    'core': '/record/core-cm-staging', 'binding': '/record/rust-cm-staging',
    'features': ['headless_host_trial', 'headless_concurrent', 'headless_audit'],
    'default_features': False, 'source_count': len(sources),
    'target_dirs': ['/record/rust-cm-target-contracts-v5', '/record/rust-cm-target-binding-v5'],
    'steps': ['contracts', 'binding_concurrent', 'binding_stopped_gate', 'release'],
})
r.save(manifest, sources)
for folder in ("core-cm-staging", "rust-cm-staging"):
    copied = snapshot / ("core" if folder.startswith("core") else "rust")
    for original in (O / folder).rglob("*"):
        if original.is_file():
            assert r.sha(original) == r.sha(copied / original.relative_to(O / folder)), original

base = ['env',
        'PATH=/work/experimental/lxr-art/toolchain/rust-1.92.0/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
        'CARGO_HOME=/work/experimental/lxr-art/cargo-home',
        'CARGO_BUILD_JOBS=2', 'CARGO_NET_OFFLINE=true',
        'CARGO_ENCODED_RUSTFLAGS=-Crelocation-model=pic',
        'CC=/usr/bin/cc', 'CXX=/usr/bin/c++',
        'GIT_DIR=/work/experimental/lxr-art/upstream/mmtk-core/.git/worktrees/mmtk-core-lxr-atomic-log',
        'GIT_WORK_TREE=/record/core-cm-staging']
manifest_arg = ['--manifest-path', '/record/rust-cm-staging/Cargo.toml', '--locked', '--offline']

def run(step, target, args):
    r.run(f'rust-{step}-{LABEL}', base + [f'CARGO_TARGET_DIR=/record/{target}',
                                  'cargo', *args], seconds=1200, rust=True)
    for name, digest in sources.items():
        assert r.sha(O / name) == digest, f'source changed during {step}: {name}'

try:
    run('contracts', 'rust-cm-target-contracts-v5',
        ['test', *manifest_arg, '--no-default-features',
         '-p', 'art-headless-mode-check', '-p', 'art-headless-gate-default-check',
         '--', '--test-threads=1'])
    contracts_log = (O / f'rust-contracts-{LABEL}.log').read_text()
    assert '4 passed; 0 failed' in contracts_log and '16 passed; 0 failed' in contracts_log, 'contract tests did not execute 20/20'
    run('binding', 'rust-cm-target-binding-v5',
        ['test', *manifest_arg, '--no-default-features', '-p', 'mmtk-art-headless-host',
         '--features', 'headless_host_trial,headless_concurrent,headless_audit',
         '--lib', '--', '--test-threads=1'])
    binding_log = (O / f'rust-binding-{LABEL}.log').read_text()
    assert '55 passed; 0 failed' in binding_log, 'binding tests did not execute 55/55'
    run('binding-stopped-gate', 'rust-cm-target-binding-v5',
        ['test', *manifest_arg, '-p', 'mmtk-art-headless-host',
         '--lib', 'headless_bridge::tests::reference_pause_gate_accepts_only_stopped_reference_phases',
         '--', '--exact', '--test-threads=1'])
    stopped_log = (O / f'rust-binding-stopped-gate-{LABEL}.log').read_text()
    assert '1 passed; 0 failed' in stopped_log, 'stopped profile gate test did not execute 1/1'
    run('release', 'rust-cm-target-binding-v5',
        ['build', *manifest_arg, '--release', '--no-default-features',
         '-p', 'mmtk-art-headless-host',
         '--features', 'headless_host_trial,headless_concurrent,headless_audit'])
    archive = O / 'rust-cm-target-binding-v5/release/libmmtk_art_headless_host.a'
    assert archive.is_file(), 'CM archive missing'
    r.save(receipt, {'label': LABEL, 'source_manifest_sha256': r.sha(manifest),
                     'archive_sha256': r.sha(archive), 'archive_bytes': archive.stat().st_size,
                     'tests': [f'rust-contracts-{LABEL}', f'rust-binding-{LABEL}',
                               f'rust-binding-stopped-gate-{LABEL}'],
                     'build': f'rust-release-{LABEL}', 'installed': False, 'test_counts': {'contracts': 20, 'binding_concurrent': 55, 'binding_stopped_gate': 1},
                     'core_v15_manifest_sha256': r.sha(O / 'core-cm-source-manifest-v15.json')})
    print('RUST CM STAGE READY', r.sha(archive), flush=True)
except BaseException as error:
    r.failure(f'rust-{LABEL}-driver', repr(error))
    raise
