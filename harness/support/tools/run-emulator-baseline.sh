#!/usr/bin/env bash
# Stock-emulator baseline only; this does not use or validate modified ART.
# Usage: run-emulator-baseline.sh setup|start|benchmark|stop
set -Eeuo pipefail
trap 'art_arc_status=$?; printf "ERROR: %s:%s exited %s\n" "${BASH_SOURCE[0]}" "$LINENO" "$art_arc_status" >&2; exit "$art_arc_status"' ERR
tools_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(dirname "$tools_dir")
sdk=${ART_ARC_SDK:-$HOME<ANDROID_SDK>/sdk}
emulator_root="$project_dir/emulator"
avd_name=AndroidARC_Stock_API37
avd_dir="$emulator_root/avd/$avd_name.avd"
serial=emulator-5556
emulator_bin="$sdk/emulator/emulator"
adb_bin="$sdk/platform-tools/adb"
image_dir="$sdk/system-images/android-37.0/google_apis_playstore/x86_64"
[[ $# == 1 ]] || { echo "Usage: $0 setup|start|benchmark|stop" >&2; exit 1; }

check_owned_avd() {
  [[ -f "$avd_dir/.androidarc-isolated" ]] || {
    echo 'Isolated AVD marker is missing; run setup first.' >&2; exit 1;
  }
}

check_running_avd() {
  local running_name
  running_name=$("$adb_bin" -s "$serial" emu avd name | tr -d '\r' | head -n 1)
  [[ $running_name == "$avd_name" ]] || {
    echo "Refusing to use unexpected emulator on $serial: $running_name" >&2; exit 1;
  }
}

case "$1" in
  setup)
    [[ -x "$emulator_bin" && -x "$adb_bin" && -f "$image_dir/system.img" ]] || {
      echo 'Required installed SDK emulator/system image is missing.' >&2; exit 1;
    }
    if [[ -e $avd_dir && ! -f "$avd_dir/.androidarc-isolated" ]]; then
      echo "Refusing to overwrite an unmarked AVD directory: $avd_dir" >&2; exit 1
    fi
    mkdir -p "$avd_dir" "$emulator_root/home" "$project_dir/results/emulator-baseline"
    python3 - "$avd_dir" "$avd_name" "$image_dir" <<'PY'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
name = sys.argv[2]
image = sys.argv[3]
# A separate descriptor/config is sufficient; no user AVD files are modified.
config = {
    'AvdId': name, 'avd.ini.displayname': 'AndroidARC isolated stock ART baseline',
    'avd.ini.encoding': 'UTF-8', 'target': 'android-37.0',
    'abi.type': 'x86_64', 'hw.cpu.arch': 'x86_64', 'hw.cpu.ncore': '4',
    'hw.ramSize': '2048', 'vm.heapSize': '256',
    'hw.lcd.width': '720', 'hw.lcd.height': '1280', 'hw.lcd.density': '320',
    'hw.gpu.enabled': 'yes', 'hw.gpu.mode': 'software',
    'hw.keyboard': 'yes', 'hw.sdCard': 'no',
    'hw.camera.back': 'none', 'hw.camera.front': 'none',
    'hw.audioInput': 'no', 'hw.audioOutput': 'no',
    'disk.dataPartition.size': '6G', 'image.sysdir.1': image + '/',
    'tag.id': 'google_apis_playstore', 'tag.display': 'Google Play',
    'PlayStore.enabled': 'true', 'showDeviceFrame': 'no',
    'fastboot.forceColdBoot': 'yes', 'fastboot.forceFastBoot': 'no',
}
(path/'config.ini').write_text(''.join(f'{k}={v}\n' for k,v in config.items()))
(path/'.androidarc-isolated').write_text('Created exclusively for AndroidARC stock-emulator measurements.\n')
(path.parent/(name+'.ini')).write_text(
    f'avd.ini.encoding=UTF-8\npath={path}\ntarget=android-37.0\n')
PY
    echo "Prepared isolated AVD: $avd_dir"
    ;;
  start)
    check_owned_avd
    if "$adb_bin" -s "$serial" get-state >/dev/null 2>&1; then
      echo "$serial is already occupied; start refused." >&2; exit 1
    fi
    printf '%s\n' "$$" > "$emulator_root/emulator.pid"
    echo "Starting $avd_name on $serial; log: $emulator_root/emulator.log"
    # Foreground exec: retain the tool's running session until measurement ends.
    exec env ANDROID_AVD_HOME="$emulator_root/avd" \
      ANDROID_EMULATOR_HOME="$emulator_root/home" ANDROID_SDK_ROOT="$sdk" \
      "$emulator_bin" -avd "$avd_name" -port 5556 -read-only \
      -no-window -no-snapshot -no-audio -no-cache -no-metrics -gpu software \
      -memory 2048 -cores 4 -datadir "$avd_dir" \
      -sdcard "$emulator_root/no-sdcard.img" > "$emulator_root/emulator.log" 2>&1
    ;;
  benchmark)
    check_owned_avd
    ready=false
    for ((attempt=1; attempt<=150; ++attempt)); do
      boot=$("$adb_bin" -s "$serial" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)
      if [[ $boot == 1 ]]; then ready=true; break; fi
      if (( attempt % 10 == 0 )); then echo "Waiting for isolated emulator boot: attempt $attempt/150"; fi
      sleep 2
    done
    [[ $ready == true ]] || { echo 'Isolated emulator did not finish booting.' >&2; exit 1; }
    check_running_avd
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    results="$project_dir/results/emulator-baseline/stock-art-$stamp-$$"
    mkdir -p "$results"
    printf '%s\n' "$results" > "$project_dir/results/emulator-baseline/latest-path.txt"
    dex="$project_dir/results/benchmarks/dex/classes.dex"
    [[ -f $dex ]] || { echo 'Compile benchmark DEX first.' >&2; exit 1; }
    shasum -a 256 "$dex" > "$results/dex-sha256.txt"
    cp "$sdk/emulator/source.properties" "$results/emulator-source.properties"
    cp "$image_dir/source.properties" "$results/image-source.properties"
    cp "$avd_dir/config.ini" "$results/avd-config.ini"
    for property in ro.build.fingerprint ro.build.version.release ro.build.version.sdk \
        ro.build.version.security_patch ro.build.type ro.debuggable ro.product.cpu.abi \
        ro.boot.qemu dalvik.vm.isa.x86_64.variant dalvik.vm.usejit; do
      printf '%s=' "$property" >> "$results/device-properties.txt"
      "$adb_bin" -s "$serial" shell getprop "$property" | tr -d '\r' >> "$results/device-properties.txt"
    done
    "$adb_bin" -s "$serial" shell uname -a > "$results/guest-kernel.txt"
    "$adb_bin" -s "$serial" shell cat /proc/meminfo > "$results/guest-meminfo-before.txt"
    "$adb_bin" -s "$serial" shell cat /sys/devices/system/cpu/online > "$results/guest-cpus-online.txt"
    "$adb_bin" -s "$serial" shell cat /apex/apex-info-list.xml |
      python3 -c 'import json, sys, xml.etree.ElementTree as E; print(json.dumps([e.attrib for e in E.parse(sys.stdin).getroot() if e.get("moduleName") in ("com.android.art", "com.android.runtime")], indent=2))' \
      > "$results/art-apex-modules.json"
    # Preserve only the resource adjustment, excluding unrelated emulator log data.
    { rg 'Increasing RAM size' "$emulator_root/emulator.log" || true; } \
      > "$results/emulator-memory-adjustments.txt"
    uname -a > "$results/host-kernel.txt"
    "$adb_bin" -s "$serial" shell mkdir -p /data/local/tmp/androidarc-baseline
    "$adb_bin" -s "$serial" push "$dex" /data/local/tmp/androidarc-baseline/classes.dex \
      > "$results/adb-push.txt" 2>&1
    art_bin=/apex/com.android.art/bin/dalvikvm64
    "$adb_bin" -s "$serial" shell test -x "$art_bin"
    "$adb_bin" -s "$serial" shell "$art_bin" -showversion \
      > "$results/art-version.txt" 2>&1
    "$adb_bin" -s "$serial" shell sha256sum "$art_bin" /apex/com.android.art/lib64/libart.so \
      > "$results/art-binary-sha256.txt"
    printf '%s\n' \
      'Unmodified installed Android emulator ART; no modified-source runtime comparison.' \
      'Headless HVF, software GPU, 4 virtual CPUs; requested RAM 2048MiB.' \
      'Emulator can raise requested RAM; see memory adjustments and guest meminfo for actual size.' \
      'Three fresh processes per workload; -Xms64m -Xmx64m -Xusejit:true.' \
      '100 warmup batches, 250 measured batches, 512 work units/batch.' \
      'Samples are whole-batch wall time, not GC pause time or physical-device performance.' \
      'Workload order fixed; host source downloads and Docker setup may run concurrently.' \
      'Guest meminfo snapshots describe guest resources, not benchmark process peak memory.' \
      > "$results/measurement-context.txt"
    for ((repeat=1; repeat<=3; ++repeat)); do
      for workload in acyclic cycles overwrite volatile-overwrite arraycopy chain-drop primitive-control; do
        echo "Stock ART: repeat $repeat/3, $workload"
        "$adb_bin" -s "$serial" shell "$art_bin" -Xms64m -Xmx64m -Xusejit:true \
          -cp /data/local/tmp/androidarc-baseline/classes.dex \
          ArcBench "$workload" 100 250 512 \
          > "$results/$workload-$repeat.json" 2> "$results/$workload-$repeat.stderr"
        python3 - "$results/$workload-$repeat.json" <<'PY'
import json, sys
record = json.load(open(sys.argv[1]))
assert record['vm'] == 'Dalvik', record['vm']
assert record['samples'] == 250 and len(record['batch_ns']) == 250
assert record['total_batch_ns'] == sum(record['batch_ns'])
assert record['max_heap_bytes'] == 64 * 1024 * 1024
PY
      done
    done
    python3 - "$results" <<'PY'
import json, math, pathlib, sys
directory = pathlib.Path(sys.argv[1])
workloads = ['acyclic', 'cycles', 'overwrite', 'volatile-overwrite',
             'arraycopy', 'chain-drop', 'primitive-control']
summary = []
for repeat in range(1, 4):
    for workload in workloads:
        path = directory/f'{workload}-{repeat}.json'
        record = json.loads(path.read_text())
        assert record['workload'] == workload
        assert record['warmup_batches'] == 100 and record['batch_size'] == 512
        ordered = sorted(record['batch_ns'])
        assert all(value >= 0 for value in ordered)
        for percentile in (50, 95, 99):
            rank = math.ceil(len(ordered) * percentile / 100) - 1
            assert record[f'p{percentile}_batch_ns'] == ordered[rank]
        assert record['max_batch_ns'] == ordered[-1]
        summary.append({'file': path.name, **{key: record[key] for key in (
            'workload', 'total_batch_ns', 'p50_batch_ns', 'p95_batch_ns',
            'p99_batch_ns', 'max_batch_ns', 'checksum')}})
    plain = json.loads((directory/f'overwrite-{repeat}.json').read_text())
    volatile = json.loads((directory/f'volatile-overwrite-{repeat}.json').read_text())
    assert plain['checksum'] == volatile['checksum']
(directory/'validation-summary.json').write_text(json.dumps({
    'classification': 'unmodified stock emulator ART baseline smoke; no ARC comparison',
    'runs': len(summary), 'samples_per_run': 250,
    'total_measured_batches': len(summary) * 250,
    'validated': ['workload identity', 'VM name', 'fixed 64MiB max heap',
                  'batch counts', 'duration sum', 'nearest-rank percentiles',
                  'max duration', 'overwrite checksum agreement'],
    'measurements': summary,
}, indent=2) + '\n')
print('All 21 stock ART workload runs validated; ordinary/volatile overwrite checksums match.')
PY
    "$adb_bin" -s "$serial" shell cat /proc/meminfo > "$results/guest-meminfo-after.txt"
    echo "Stock ART results: $results"
    ;;
  stop)
    check_owned_avd
    check_running_avd
    "$adb_bin" -s "$serial" emu kill
    ;;
  *) echo "Unknown command: $1" >&2; exit 1 ;;
esac
