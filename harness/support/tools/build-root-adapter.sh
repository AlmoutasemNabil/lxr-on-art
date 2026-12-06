#!/usr/bin/env bash
# Targeted native-only validation; invoked by run-art-container.sh root-adapter.
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/art-common.sh"
art_arc_check
[[ $ART_ARC_LABEL != baseline ]] || art_arc_die 'Use a separate root-adapter result label.'
phase=${1:-}
[[ $# == 1 && ( $phase == build || $phase == verify ) ]] ||
  art_arc_die 'Usage: build-root-adapter.sh build|verify (through the host wrapper)'
art_arc_log root-adapter
art_arc_set_output
adapter_expected_out=$OUT_DIR
[[ -n ${ART_ARC_BASELINE_SOURCE_RECORD:-} && -n ${ART_ARC_NATIVE_RECORD:-} ]] ||
  art_arc_die 'A prior baseline source record and fresh native result directory are required.'
[[ $(git -C art rev-parse HEAD) == 6484611fd45e69db9f33f98bfd6864014b030ecf ]] ||
  art_arc_die 'This native adapter targets exactly ART 6484611.'
[[ -f art/tools/rc-root-experiment/Android.bp ]] || art_arc_die 'Apply patch 0003 first.'

adapter_dir="$ART_ARC_NATIVE_RECORD/root-adapter"
mkdir -p "$adapter_dir"
adapter_status() {
  python3 - "$adapter_dir/status.json" "$1" "${2:-false}" "${3:-0}" <<'PY'
import json
from pathlib import Path
import sys
path = Path(sys.argv[1])
temporary = path.with_suffix('.json.tmp')
temporary.write_text(json.dumps({
    'phase': sys.argv[2], 'native_tests_verified': sys.argv[3] == 'true',
    'exit_code': int(sys.argv[4]), 'expected_tests_per_isa': 12,
    'scope': 'synchronous native root callback and immediate writeback',
    'collector_changed': False, 'rust_binding_linked': False,
    'deferred_root_tracing_supported': False,
}, indent=2) + '\n')
temporary.replace(path)
PY
}
if [[ $phase == build ]]; then
  [[ ! -e $adapter_dir/status.json ]] || art_arc_die 'Refusing to reuse a root-adapter phase record.'
else
  python3 - "$adapter_dir/status.json" <<'PY'
import json
from pathlib import Path
import sys
record = json.loads(Path(sys.argv[1]).read_text())
if record.get('phase') != 'built' or record.get('native_tests_verified') is not False:
    raise SystemExit('A completed build phase in this fresh record is required')
PY
fi
trap 'adapter_exit=$?; if [[ $adapter_exit != 0 ]]; then adapter_status failed false "$adapter_exit" || :; fi' EXIT
if [[ $phase == build ]]; then
  adapter_status preparing
else
  sha256sum -c "$adapter_dir/patches-sha256.txt"
  for adapter_patch in 0001-art-reference-graph-census.patch \
      0002-art-reference-store-observer.patch 0003-art-synchronous-root-adapter.patch; do
    cmp -- "$ART_ARC_WORK/patches/$adapter_patch" "$adapter_dir/patches/$adapter_patch"
  done
fi

# Require the exact ordered source series, including all untracked new files.
# There is deliberately no fallback to an unpatched/unchecked manifest record.
python3 "$ART_ARC_WORK/tools/verify-prior-source-record.py" \
  "$ART_ARC_SOURCE" "$ART_ARC_WORK/results/$ART_ARC_BASELINE_SOURCE_RECORD" \
  --art-patch "$ART_ARC_WORK/patches/0001-art-reference-graph-census.patch" \
  --art-patch "$ART_ARC_WORK/patches/0002-art-reference-store-observer.patch" \
  --art-patch "$ART_ARC_WORK/patches/0003-art-synchronous-root-adapter.patch" \
  | tee "$adapter_dir/source-verification-$phase.txt"

if [[ $phase == verify ]]; then
  [[ -n ${ART_ARC_GTEST_RUN_DIR:-} ]] || art_arc_die 'Missing native gtest run record.'
  sha256sum -c "$adapter_dir/build-binaries-sha256.txt"
  python3 "$ART_ARC_WORK/tools/verify-gtest-xml.py" "$OUT_DIR" art_rc_root_adapter_tests \
    --run-record "$ART_ARC_GTEST_RUN_DIR/art_rc_root_adapter_tests/run-record.json" \
    | tee "$adapter_dir/gtest-verification.txt"
  cp "$ART_ARC_GTEST_RUN_DIR/art_rc_root_adapter_tests/run-record.json" \
    "$adapter_dir/run-record.json"
  adapter_status complete true
  printf '%s\n' "$adapter_dir" > "$ART_ARC_WORK/results/latest-art-root-adapter-path.txt"
  printf 'Verified all 12 native root-adapter cases on each host ISA: %s\n' "$adapter_dir"
  exit 0
fi

cp "${BASH_SOURCE[0]}" "$adapter_dir/build-root-adapter.sh"
printf '%s\n' "$OUT_DIR" > "$adapter_dir/output-directory.txt"
printf '%s\n' "$ART_ARC_LOG" > "$adapter_dir/build-log-path.txt"
git -C art rev-parse HEAD > "$adapter_dir/art-commit.txt"
git -C art status --porcelain=v1 > "$adapter_dir/art-status.txt"
mkdir "$adapter_dir/patches"
for adapter_patch in 0001-art-reference-graph-census.patch \
    0002-art-reference-store-observer.patch 0003-art-synchronous-root-adapter.patch; do
  cp "$ART_ARC_WORK/patches/$adapter_patch" "$adapter_dir/patches/$adapter_patch"
done
sha256sum "$adapter_dir"/patches/*.patch > "$adapter_dir/patches-sha256.txt"
tar -C art -czf "$adapter_dir/native-root-source.tar.gz" \
  build/Android.gtest.mk tools/rc-root-experiment
sha256sum "$adapter_dir/native-root-source.tar.gz" > "$adapter_dir/source-archive-sha256.txt"
if [[ ${ART_ARC_OUT_LABEL:-$ART_ARC_LABEL} != "$ART_ARC_LABEL" ]]; then
  cp "$ART_ARC_WORK/results/preserved-baseline.json" "$adapter_dir/preserved-baseline.json"
fi

# Preserve the already-built observer configuration while adding only this test
# target. No Java driver, full build-art-host, benchmark, or Rust build is invoked.
export ART_ENABLE_RC_STORE_OBSERVER=true
export SOONG_ALLOW_MISSING_DEPENDENCIES=true
set +u
source build/envsetup.sh
banchan com.android.art x86_64
unset TARGET_BUILD_APPS
export TARGET_BUILD_UNBUNDLED=true
[[ $OUT_DIR == "$adapter_expected_out" ]] || art_arc_die 'AOSP setup changed OUT_DIR.'
adapter_status building
m -j"$ART_ARC_JOBS" \
  test-art-host-gtest-dependencies-art_rc_root_adapter_tests32 \
  test-art-host-gtest-dependencies-art_rc_root_adapter_tests64
set -u
adapter_host="$OUT_DIR/host/linux-x86"
sha256sum \
  "$adapter_host/nativetest/art_rc_root_adapter_tests/art_rc_root_adapter_tests" \
  "$adapter_host/nativetest64/art_rc_root_adapter_tests/art_rc_root_adapter_tests" \
  "$adapter_host/lib/libartd.so" "$adapter_host/lib64/libartd.so" \
  > "$adapter_dir/build-binaries-sha256.txt"
adapter_status built
