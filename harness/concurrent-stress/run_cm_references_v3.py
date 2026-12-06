"""Run FinalMark reference semantics in the Linux correctness container."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, '/tools')
sys.path.insert(0, '/record/cm-reference-staging')
import host_art_boot as boot
from validate_reference_v2 import validate

O = Path('/record')
S = O/'cm-reference-staging'
H = Path('/src/out/mmtk-headless-v2/host/linux-x86')

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(path, data): Path(path).write_text(json.dumps(data, indent=2) + '\n')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('variant', choices=('debug', 'release'))
    parser.add_argument('label')
    args = parser.parse_args()
    directory = O/args.label
    directory.mkdir()
    result = {'status': 'running', 'variant': args.variant, 'scope': 'correctness_only',
              'driver_sha256': sha(__file__), 'validator_sha256': sha(S/'validate_reference_v2.py')}
    save(directory/'run.json', result)
    try:
        receipt = json.loads((O/'build-receipt.json').read_text())
        assert receipt['lxr_audit'] is True and receipt['concurrent_enabled'] is True
        artifacts = [*receipt['artifacts'].values(), receipt['collector']]
        for artifact in artifacts: assert sha(artifact['path']) == artifact['sha256'], artifact['path']
        java = json.loads((S/'reference-java-v3/build-receipt.json').read_text())
        manifest = S/'reference-java-v3-source.json'
        assert sha(manifest) == java['source_manifest_sha256']
        for name, digest in json.loads(manifest.read_text())['files'].items():
            assert sha(S/name) == digest, name
        source = S/'ReferenceConcurrentFixture.java'
        dex = S/'reference-java-v3/dex/classes.dex'
        assert sha(dex) == java['artifacts']['dex/classes.dex']
        images = json.loads((O/'boot-images-v4/images.json').read_text())
        assert images['complete']
        for name, digest in images['generated_images'].items():
            assert sha(H/'apex/art_boot_images/javalib'/name) == digest, name
        config = boot.boot_configuration(H, 64)
        jni = H/'lib64'/('libart_headless_smoked.so' if args.variant == 'debug' else 'libart_headless_smoke.so')
        argv = ['bash', str(H/'bin/art'), '--64', '--no-compile']
        if args.variant == 'debug': argv.append('--debug')
        argv += config['runtime_flags'] + ['-Xint', '-Xusejit:false', '-Xgc:MS',
            '-XX:BackgroundGC=MS', '-Xms64m', '-Xmx64m', '-XX:MMTkHostTrial',
            '-cp', str(dex), 'ReferenceConcurrentFixture', str(jni), 'references']
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(('MMTK_', 'ART_ARC_', 'ART_LXR_'))
               and k not in ('JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS',
                   'ANDROID_DATA', 'ART_TEST_DATA', 'LD_PRELOAD', 'LD_AUDIT', 'LD_LIBRARY_PATH')}
        env.update(ANDROID_HOST_OUT=str(H), ANDROID_BUILD_TOP='/src', ANDROID_LOG_TAGS='*:w',
                   LC_ALL='C', ART_ARC_PROCESS_GUARD='fork-token', ART_LXR_COLLECTION_LOG='1',
                   ART_LXR_CONCURRENT_AUDIT='1')
        result.update(argv=argv, boot=config, build_receipt_sha256=sha(O/'build-receipt.json'),
                      java_receipt_sha256=sha(S/'reference-java-v3/build-receipt.json'),
                      source_sha256=sha(source), dex_sha256=sha(dex),
                      environment={k: v for k, v in env.items() if k.startswith(('ART_', 'MMTK_'))})
        save(directory/'run.json', result)
        with (directory/'stdout.jsonl').open('x') as out, (directory/'stderr.log').open('x') as err:
            process = subprocess.run(argv, cwd=directory, env=env, stdout=out, stderr=err, timeout=300)
        result['exit_code'] = process.returncode
        assert process.returncode == 0, 'ART exited ' + str(process.returncode)
        boot.reject_imageless_fallback((directory/'stderr.log').read_text())
        evidence = validate(directory/'stdout.jsonl', directory/'stderr.log')
        for artifact in artifacts: assert sha(artifact['path']) == artifact['sha256']
        assert sha(source) == result['source_sha256'] and sha(dex) == result['dex_sha256']
        assert boot.boot_configuration(H, 64) == config
        save(directory/'evidence.json', evidence)
        result.update(status='passed', first_counts=evidence['first_counts'], full_counts=evidence['full_counts'])
        print('PASS', args.label, result['first_counts'], result['full_counts'], flush=True)
    except BaseException as error:
        result.update(status='failed', error=repr(error))
        with (O/'failures.jsonl').open('a') as ledger:
            ledger.write(json.dumps({'id': 'CM-NATIVE-' + args.label,
                'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'category': 'native_concurrent_reference_correctness', 'status': 'open',
                'run': args.label, 'summary': repr(error)}) + '\n')
        raise
    finally:
        save(directory/'run.json', result)

if __name__ == '__main__': main()
