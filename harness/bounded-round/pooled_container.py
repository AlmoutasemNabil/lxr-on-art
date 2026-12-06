"""Container layout shared by the pooled controller and sample launcher; no side effects."""
import json
from pathlib import Path
import subprocess

OWNER_LABEL = 'androidarc.signal.pool'
COLLECTOR_LABEL = 'androidarc.signal.collector'


def create_command(context, collector, measurement, name, token):
    assert context['cpus'] == '0,1'
    selected = context['collectors'][collector]
    argv = ['docker', 'run', '--detach', '--init', '--pull=never', '--network=none',
            '--ulimit', 'core=0', '--name', name,
            '--label', OWNER_LABEL + '=' + token,
            '--label', COLLECTOR_LABEL + '=' + collector,
            '--cpuset-cpus', context['cpus'], '--memory=4g', '--memory-swap=4g',
            '--tmpfs', '/tmp:rw,exec,size=512m', '--workdir', '/src']
    mounts = [(context['source'], '/src', True),
              (selected['art_host'], '/src/art', True),
              (selected['output_host'], selected['output_container'], True),
              (context['old_record'], '/record', True),
              (str(measurement), '/measurement', False), (context['tools'], '/tools', True)]
    if selected.get('boot_overlay'):
        mounts.append((selected['boot_overlay'], selected['output_container'] +
                       '/host/linux-x86/apex/art_boot_images/javalib', True))
    baseline = Path('<WORKSPACE>/results/lxr-exploratory-20261120')
    mounts += [(str(measurement), '/round', False),
               (str(baseline / 'benchmark-v4'), '/measurement/benchmark-v4', True),
               (str(baseline / 'native-metrics/stock'), '/measurement/native-metrics/stock', True)]
    for source, destination, readonly in mounts:
        argv += ['--mount', 'type=bind,src=' + source + ',dst=' + destination +
                 (',readonly' if readonly else '')]
    return argv + [context['image'], 'sleep', 'infinity']


def inspect_owned(name, token, collector=None):
    rows = json.loads(subprocess.check_output(['docker', 'inspect', name], text=True, timeout=30))
    assert len(rows) == 1
    row = rows[0]
    labels = row['Config'].get('Labels') or {}
    assert labels.get(OWNER_LABEL) == token, 'Container ownership mismatch'
    if collector is not None:
        assert labels.get(COLLECTOR_LABEL) == collector
    return row
