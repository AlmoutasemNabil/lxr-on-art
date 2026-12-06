#!/usr/bin/env bash
# Linux container only. Requires the corresponding ART host build to succeed.
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/art-common.sh"
art_arc_check
art_arc_log benchmark
[[ ${ART_ARC_OUT_LABEL:-$ART_ARC_LABEL} == "$ART_ARC_LABEL" ]] || \
  art_arc_die 'Benchmarks require an output matching the runtime label.'
if [[ $ART_ARC_LABEL == baseline ]]; then
  [[ -z $(git -C "$ART_ARC_SOURCE/art" status --porcelain=v1) ]] ||
    art_arc_die 'Refusing to measure modified ART source under the baseline label.'
  if [[ -n ${ART_ARC_BASELINE_SOURCE_RECORD:-} ]]; then
    python3 "$ART_ARC_WORK/tools/verify-prior-source-record.py" \
      "$ART_ARC_SOURCE" "$ART_ARC_WORK/results/$ART_ARC_BASELINE_SOURCE_RECORD"
  fi
fi
art_arc_repeats=${ART_ARC_REPEATS:-5}
[[ $art_arc_repeats =~ ^[1-9][0-9]*$ ]] || art_arc_die 'ART_ARC_REPEATS must be positive.'
export ANDROID_BUILD_TOP="$ART_ARC_SOURCE"
export ANDROID_HOST_OUT="$ART_ARC_SOURCE/out/$ART_ARC_LABEL/host/linux-x86"
[[ -x $ANDROID_HOST_OUT/bin/dalvikvm64 ]] || art_arc_die 'Build ART first; no alternative JVM will be substituted.'
[[ -x $ANDROID_HOST_OUT/bin/art ]] || art_arc_die 'The installed ART launcher is missing.'
benchmark_dex="$ART_ARC_WORK/results/benchmarks/dex/classes.dex"
[[ -f $benchmark_dex ]] || art_arc_die 'Compile the benchmark DEX first.'
python3 - "$ART_ARC_WORK" <<'PY'
import hashlib, json, pathlib, sys
work = pathlib.Path(sys.argv[1])
record = json.loads((work / 'results/benchmarks/inputs.json').read_text())
if record != {
    'source_sha256': hashlib.sha256((work / 'benchmarks/java/ArcBench.java').read_bytes()).hexdigest(),
    'dex_sha256': hashlib.sha256((work / 'results/benchmarks/dex/classes.dex').read_bytes()).hexdigest(),
}:
    raise SystemExit('Benchmark source/DEX changed since compilation; compile them again')
PY
# Require observed weak/phantom collection, soft-reference pressure handling,
# and finalizer resurrection before collecting any performance measurements.
bash "$ART_ARC_WORK/tools/check-reference-semantics.sh" host
stamp=$(date -u +%Y%m%dT%H%M%SZ)
bench_dir="$ART_ARC_WORK/results/${ART_ARC_LABEL}-benchmark-${stamp}-$$"
mkdir -p "$bench_dir"
cp "$ART_ARC_WORK/benchmarks/java/ArcBench.java" "$bench_dir/ArcBench.java"
cp "$ART_ARC_WORK/results/benchmarks/inputs.json" "$bench_dir/inputs.json"
cp "$benchmark_dex" "$bench_dir/classes.dex"
benchmark_dex="$bench_dir/classes.dex"
boot_flag_text=$(python3 "$ART_ARC_WORK/tools/host_art_boot.py" flags --host-out "$ANDROID_HOST_OUT" --bits 64 --record "$bench_dir/boot-configuration.json")
mapfile -t boot_flags <<< "$boot_flag_text"
export ANDROID_LOG_TAGS='*:w'  # Keep image-fallback errors visible.
sha256sum "$benchmark_dex" > "$bench_dir/input-sha256.txt"
git -C "$ART_ARC_SOURCE/art" rev-parse HEAD > "$bench_dir/art-commit.txt"
git -C "$ART_ARC_SOURCE/art" diff > "$bench_dir/art-changes.diff"
printf '%s\n' '-Xms64m -Xmx64m -Xusejit:true; 100 warmup batches, 1000 samples, 1024 units/batch; --no-compile' > "$bench_dir/configuration.txt"
cp "$ANDROID_HOST_OUT/bin/art" "$bench_dir/installed-art-launcher.sh"
sha256sum "$ANDROID_HOST_OUT/bin/dalvikvm64" "$ANDROID_HOST_OUT/lib64/libart.so" > "$bench_dir/runtime-sha256.txt"
uname -a > "$bench_dir/kernel.txt"
cat /proc/cpuinfo > "$bench_dir/cpuinfo.txt"
cat /proc/meminfo > "$bench_dir/meminfo-before.txt"
for limit in cpu.max memory.max cpuset.cpus.effective; do
  if [[ -f /sys/fs/cgroup/$limit ]]; then
    cat "/sys/fs/cgroup/$limit" > "$bench_dir/cgroup-$limit.txt"
  fi
done
printf '%s\n' \
  'Deterministically shuffled workload order; seed 20261110, retained in execution-order.tsv.' \
  'Fresh ART process for every run. Timing JSON measures warmed whole batches, not GC pauses.' \
  'GNU time records whole-process CPU and peak RSS, including VM startup and warmup.' \
  'Shared Mac/Linux VM and external storage; this is not a physical-device result.' \
  > "$bench_dir/measurement-context.txt"
python3 - "$art_arc_repeats" > "$bench_dir/execution-order.tsv" <<'PY'
import random, sys
workloads = ['acyclic', 'cycles', 'overwrite', 'volatile-overwrite',
             'arraycopy', 'chain-drop', 'primitive-control']
rng = random.Random(20261110)
for repeat in range(1, int(sys.argv[1]) + 1):
    order = workloads.copy()
    rng.shuffle(order)
    for workload in order:
        print(f'{repeat}\t{workload}')
PY
while IFS=$'\t' read -r repeat workload; do
    # Upstream tools/art establishes the boot image, library path and data dir.
    printf '%s\t%s\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$repeat" "$workload" \
      > "$bench_dir/current-run.txt"
    timeout --foreground -k 10s 300s /usr/bin/time -v -o "$bench_dir/$workload-$repeat.resources.txt" \
      bash "$ANDROID_HOST_OUT/bin/art" --64 --no-compile \
      "${boot_flags[@]}" -Xms64m -Xmx64m -Xusejit:true -cp "$benchmark_dex" \
      ArcBench "$workload" 100 1000 1024 \
      > "$bench_dir/$workload-$repeat.json" 2> "$bench_dir/$workload-$repeat.stderr"
    python3 "$ART_ARC_WORK/tools/host_art_boot.py" check-stderr "$bench_dir/$workload-$repeat.stderr"
    python3 - "$bench_dir/$workload-$repeat.json" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    result = json.load(stream)
assert result['vm'] == 'Dalvik', 'Expected ART/Dalvik VM identification'
assert len(result['batch_ns']) == result['samples']
PY
done < "$bench_dir/execution-order.tsv"
python3 "$ART_ARC_WORK/tools/validate-benchmarks.py" "$bench_dir" \
  --repeats "$art_arc_repeats" --warmup 100 --samples 1000 --size 1024
cat /proc/meminfo > "$bench_dir/meminfo-after.txt"
if [[ $ART_ARC_LABEL == baseline ]]; then
  printf '%s\n' "$bench_dir" > "$ART_ARC_WORK/results/latest-baseline-benchmark-path.txt"
fi
printf 'Host ART benchmark results: %s\n' "$bench_dir"
