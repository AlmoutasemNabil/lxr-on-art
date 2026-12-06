"""Reject incompatible invocation profiles before accepting compiled evidence."""
from pathlib import Path
import json, os, subprocess, sys
sys.path.insert(0, '/tools')
import host_art_boot as boot

O = Path('/record')
H = Path('/src/out/mmtk-headless-v2/host/linux-x86')
root = O / sys.argv[1]
root.mkdir()
j = json.loads((O / 'java-build.json').read_text())
runtime = boot.boot_configuration(H, 64)['runtime_flags']
base = ['bash', str(H/'bin/art'), '--64', '--no-compile', '--debug', *runtime,
        '-Xint', '-Xusejit:true', '-Xgc:MS', '-XX:BackgroundGC=MS',
        '-Xms64m', '-Xmx64m', '-XX:MMTkHostTrial']
base_env = {k:v for k,v in os.environ.items() if not k.startswith(('MMTK_', 'ART_ARC_'))
            and k not in ('LD_PRELOAD', 'LD_AUDIT', 'LD_LIBRARY_PATH', 'JAVA_TOOL_OPTIONS',
                         '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS', 'ANDROID_DATA', 'ART_TEST_DATA')}
base_env.update(ANDROID_HOST_OUT=str(H), ANDROID_BUILD_TOP='/src', ANDROID_LOG_TAGS='*:w',
    LC_ALL='C', ART_ARC_COMPILED_OWNERSHIP='optimized', ART_ARC_PROCESS_GUARD='fork-token',
    ART_ARC_COMPILED_DEX_CHECKSUM=str(j['dex_checksum']), ART_ARC_COMPILED_FAST_LOG='0')
cases = [
    ('unknown-mode', {'ART_ARC_COMPILED_OWNERSHIP':'invalid'}, '-Xusejit:true',
     'invalid ART_ARC_COMPILED_OWNERSHIP mode'),
    ('stock-with-lxr', {'ART_ARC_COMPILED_OWNERSHIP':'stock'}, None,
     'compiled ownership requires -Xint, restricted JIT, and matching collector mode'),
    ('no-jit', {}, '-Xusejit:true',
     'compiled ownership requires -Xint, restricted JIT, and matching collector mode'),
    ('no-interpreter-default', {}, '-Xint',
     'compiled ownership requires -Xint, restricted JIT, and matching collector mode'),
    ('wrong-checksum', {'ART_ARC_COMPILED_DEX_CHECKSUM':str(j['dex_checksum'] ^ 1)}, None,
     'compiled ownership DEX checksum mismatch'),
    ('malformed-checksum', {'ART_ARC_COMPILED_DEX_CHECKSUM':'-1'}, None,
     'compiled ownership DEX checksum mismatch'),
    ('invalid-fast-setting', {'ART_ARC_COMPILED_FAST_LOG':'invalid'}, None,
     'invalid inline field-log setting'),
]
results = []
for name, override, remove, expected in cases:
    directory = root / name
    directory.mkdir()
    args = [a for a in base if a != remove]
    if name in ('no-jit','unknown-mode'): args.append('-Xusejit:false')
    args += ['-cp', '/record/dex/classes.dex', 'CompiledOwnershipFixture',
             str(H/'lib64/libart_headless_smoked.so'), 'optimized', str(directory)]
    env = dict(base_env, **override)
    with (directory/'stdout.log').open('w') as out, (directory/'stderr.log').open('w') as err:
        result = subprocess.run(args, cwd=directory, env=env, stdout=out, stderr=err, timeout=60)
    stderr = (directory/'stderr.log').read_text()
    stdout = (directory/'stdout.log').read_text()
    passed = result.returncode != 0 and expected in stderr and '"event":"compiled"' not in stdout
    row = dict(case=name, passed=passed, exit_code=result.returncode, expected=expected, argv=args,
               environment_override=override)
    results.append(row)
    (root/'results.json').write_text(json.dumps(results, indent=2)+'\n')
    assert passed, name + ' did not reject for the expected reason'
    print('PASS', name, flush=True)
