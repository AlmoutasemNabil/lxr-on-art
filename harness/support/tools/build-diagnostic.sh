#!/usr/bin/env bash
# Requires source sync, baseline build/tests, and the exact diagnostic patch.
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/art-common.sh"
art_arc_check
[[ $ART_ARC_LABEL != baseline ]] || art_arc_die 'Use a non-baseline label for the diagnostic.'
art_arc_log diagnostic
art_arc_set_output
phase=${1:-}
[[ $# == 1 && ( $phase == build || $phase == fixtures ) ]] || \
  art_arc_die 'Usage: build-diagnostic.sh build|fixtures (run through the host wrapper)'
[[ -f art/tools/rc-experiment/Android.bp ]] || art_arc_die 'Apply the diagnostic patch first.'
if [[ -n ${ART_ARC_BASELINE_SOURCE_RECORD:-} ]]; then
  python3 "$ART_ARC_WORK/tools/verify-prior-source-record.py" \
    "$ART_ARC_SOURCE" "$ART_ARC_WORK/results/$ART_ARC_BASELINE_SOURCE_RECORD" \
    --art-patch "$ART_ARC_WORK/patches/0001-art-reference-graph-census.patch"
else
  bash "$ART_ARC_WORK/tools/lock-manifest.sh"
fi
set +u
export SOONG_ALLOW_MISSING_DEPENDENCIES=true
source build/envsetup.sh
banchan com.android.art x86_64
unset TARGET_BUILD_APPS
export TARGET_BUILD_UNBUNDLED=true
printf 'Host ART configuration: TARGET_BUILD_APPS unset; TARGET_BUILD_UNBUNDLED=true\n'
mkdir -p "$OUT_DIR"
if [[ $phase == build ]]; then
  m -j"$ART_ARC_JOBS" build-art-host libart_rc_snapshot-host libart_rc_snapshotd-host d8 \
    test-art-host-gtest-dependencies-art_rc_graph_tests32 \
    test-art-host-gtest-dependencies-art_rc_graph_tests64 \
    test-art-host-gtest-dependencies-art_rc_snapshot_tests32 \
    test-art-host-gtest-dependencies-art_rc_snapshot_tests64
  exit 0
fi
[[ -n ${ART_ARC_GTEST_RUN_DIR:-} ]] || art_arc_die 'Missing successful native test run records.'
for module in art_rc_graph_tests art_rc_snapshot_tests; do
  python3 "$ART_ARC_WORK/tools/verify-gtest-xml.py" "$OUT_DIR" "$module" \
    --run-record "$ART_ARC_GTEST_RUN_DIR/$module/run-record.json"
done
export ANDROID_BUILD_TOP="$ART_ARC_SOURCE"
export ANDROID_HOST_OUT
ANDROID_HOST_OUT=$(get_abs_build_var HOST_OUT)
art_arc_javac="$(get_abs_build_var ANDROID_JAVA_TOOLCHAIN)/javac"
set -u
[[ -x $art_arc_javac && -x $ANDROID_HOST_OUT/bin/d8 ]] || art_arc_die 'Built Java/DEX tools are missing.'
[[ -x $ANDROID_HOST_OUT/bin/art && -x $ANDROID_HOST_OUT/bin/dalvikvm64 ]] || art_arc_die 'Build baseline host ART before running the diagnostic.'
benchmark_dex="$ART_ARC_WORK/results/benchmarks/dex/classes.dex"
[[ -f $benchmark_dex ]] || art_arc_die 'Compile the benchmark DEX first.'
stamp=$(date -u +%Y%m%dT%H%M%SZ)
diagnostic_dir="$ART_ARC_WORK/results/${ART_ARC_LABEL}-diagnostic-${stamp}-$$"
mkdir -p "$diagnostic_dir/classes" "$diagnostic_dir/dex"
boot_flag_text=$(python3 "$ART_ARC_WORK/tools/host_art_boot.py" flags --host-out "$ANDROID_HOST_OUT" --bits 64 --record "$diagnostic_dir/boot-configuration.json")
mapfile -t boot_flags <<< "$boot_flag_text"
export ANDROID_LOG_TAGS='*:w'  # Keep image-fallback errors visible.
printf '%s\n' "$OUT_DIR" > "$diagnostic_dir/output-directory.txt"
cp "$ART_ARC_GTEST_RUN_DIR/art_rc_graph_tests/run-record.json" "$diagnostic_dir/graph-tests-run-record.json"
cp "$ART_ARC_GTEST_RUN_DIR/art_rc_snapshot_tests/run-record.json" "$diagnostic_dir/snapshot-tests-run-record.json"
if [[ ${ART_ARC_OUT_LABEL:-$ART_ARC_LABEL} != "$ART_ARC_LABEL" ]]; then
  cp "$ART_ARC_WORK/results/preserved-baseline.json" "$diagnostic_dir/preserved-baseline.json"
fi
cp art/tools/rc-experiment/ArtRcSnapshot.java "$diagnostic_dir/ArtRcSnapshot.java"
"$art_arc_javac" --release 11 -d "$diagnostic_dir/classes" "$diagnostic_dir/ArtRcSnapshot.java"
"$ANDROID_HOST_OUT/bin/d8" --min-api 26 --output "$diagnostic_dir/dex" \
  "$diagnostic_dir/classes/ArtRcSnapshot.class"
driver_dex="$diagnostic_dir/dex/classes.dex"
[[ -s $driver_dex ]] || art_arc_die 'The Java diagnostic did not produce DEX.'
sha256sum "$driver_dex" "$benchmark_dex" "$diagnostic_dir/ArtRcSnapshot.java" \
  > "$diagnostic_dir/input-sha256.txt"
git -C art rev-parse HEAD > "$diagnostic_dir/art-commit.txt"
git -C art diff > "$diagnostic_dir/art-changes.diff"
cp "$ANDROID_HOST_OUT/bin/art" "$diagnostic_dir/installed-art-launcher.sh"
"$art_arc_javac" -version > "$diagnostic_dir/javac-version.txt" 2>&1
printf '%s\n' 'Diagnostic smoke checks only; discard workload timings as performance evidence.' \
  'Both release/debug variants; --64 --no-compile; -Xms64m -Xmx64m; cycles 3 10 128.' \
  > "$diagnostic_dir/configuration.txt"

for variant in release debug; do
  launcher_flags=(--64 --no-compile)
  library=art_rc_snapshot
  runtime_library=libart.so
  if [[ $variant == debug ]]; then
    launcher_flags+=(--debug)
    library=art_rc_snapshotd
    runtime_library=libartd.so
  fi
  # Test libraries are installed under nativetest64, possibly in a module
  # subdirectory. Do not accidentally use a 32-bit or stale intermediate .so.
  library_file=$(python3 - "$ANDROID_HOST_OUT/nativetest64" "lib$library.so" <<'PY'
from pathlib import Path
import sys
paths = sorted({p.resolve() for p in Path(sys.argv[1]).rglob(sys.argv[2]) if p.is_file()})
if len(paths) != 1:
    raise SystemExit(f'Expected one installed {sys.argv[2]}, found {paths}')
print(paths[0])
PY
  )
  library_dir=$(dirname "$library_file")
  sha256sum "$library_file" "$ANDROID_HOST_OUT/lib64/$runtime_library" \
    "$ANDROID_HOST_OUT/bin/dalvikvm64" > "$diagnostic_dir/$variant-binaries-sha256.txt"
  java_flags=("${boot_flags[@]}" -Xms64m -Xmx64m "-Djava.library.path=$library_dir" "-Dart.rc.library=$library"
    -cp "$driver_dex:$benchmark_dex")
  for mode in empty cycles; do
    workload_args=()
    verify_args=()
    if [[ $mode == cycles ]]; then
      workload_args=(cycles 3 10 128)
      verify_args=(--workload cycles --samples 10)
    fi
    timeout --foreground -k 10s 300s bash "$ANDROID_HOST_OUT/bin/art" \
      "${launcher_flags[@]}" "${java_flags[@]}" ArtRcSnapshot "${workload_args[@]}" \
      > "$diagnostic_dir/$variant-$mode.jsonl" 2> "$diagnostic_dir/$variant-$mode.stderr"
    python3 "$ART_ARC_WORK/tools/host_art_boot.py" check-stderr "$diagnostic_dir/$variant-$mode.stderr"
    python3 "$ART_ARC_WORK/tools/verify-art-census.py" \
      "$diagnostic_dir/$variant-$mode.jsonl" "${verify_args[@]}"
  done
  # Exercise Java -> JNI exception translation as well as successful capture.
  if timeout --foreground -k 10s 300s bash "$ANDROID_HOST_OUT/bin/art" \
      "${launcher_flags[@]}" "${java_flags[@]}" -Dart.rc.max_nodes=1 ArtRcSnapshot \
      > "$diagnostic_dir/$variant-capacity.stdout" 2> "$diagnostic_dir/$variant-capacity.stderr"; then
    art_arc_die 'Expected the deliberately undersized JNI capture to fail.'
  else
    capture_status=$?
    [[ $capture_status == 1 ]] || art_arc_die "Capacity check exited $capture_status, not the expected Java failure."
    python3 "$ART_ARC_WORK/tools/host_art_boot.py" check-stderr "$diagnostic_dir/$variant-capacity.stderr"
    python3 - "$diagnostic_dir/$variant-capacity.stderr" <<'PY'
from pathlib import Path
import sys
error = Path(sys.argv[1]).read_text()
if 'java.lang.IllegalStateException: snapshot node capacity exceeded' not in error:
    raise SystemExit('JNI capacity failure did not report the expected Java exception')
PY
  fi
done
printf '%s\n' "$diagnostic_dir" > "$ART_ARC_WORK/results/latest-art-diagnostic-path.txt"
printf 'Native ART libraries, gtests, and release/debug Java/DEX/JNI checks passed: %s\n' "$diagnostic_dir"
printf 'This diagnostic does not replace the collector or demonstrate a speedup.\n'
