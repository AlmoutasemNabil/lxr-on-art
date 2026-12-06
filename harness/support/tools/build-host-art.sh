#!/usr/bin/env bash
# Build-only stage. The host wrapper runs tests with a separate image mount.
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/art-common.sh"
art_arc_check
phase=${1:-build}
[[ $# -le 1 ]] || art_arc_die 'Usage: build-host-art.sh [build|prepare-tests|prepare-all]'
case "$phase" in build|prepare-tests|prepare-all) ;; *) art_arc_die "Unknown phase: $phase; use the host wrapper for execution." ;; esac
[[ -f build/envsetup.sh && -d art/runtime ]] || art_arc_die 'The reduced ART source sync is not complete.'
art_arc_log "host-$phase"
if [[ -n ${ART_ARC_BASELINE_SOURCE_RECORD:-} ]]; then
  [[ $ART_ARC_LABEL == baseline ]] || art_arc_die 'Prior clean source records are only accepted for baseline builds.'
  python3 "$ART_ARC_WORK/tools/verify-prior-source-record.py" \
    "$ART_ARC_SOURCE" "$ART_ARC_WORK/results/$ART_ARC_BASELINE_SOURCE_RECORD"
else
  bash "$ART_ARC_WORK/tools/lock-manifest.sh"
fi

# AOSP shell helpers intentionally access optional, unset environment variables.
set +u
export SOONG_ALLOW_MISSING_DEPENDENCIES=true
export OUT_DIR="$ART_ARC_SOURCE/out/$ART_ARC_LABEL"
source build/envsetup.sh
banchan com.android.art x86_64
# Host tools need reduced-tree platform libraries. App mode instead exposes NDK
# SDK variants to Make, but master-art contains platform runtime snapshots.
unset TARGET_BUILD_APPS
export TARGET_BUILD_UNBUNDLED=true
printf 'Host ART configuration: TARGET_BUILD_APPS unset; TARGET_BUILD_UNBUNDLED=true\n'

printf 'Output directory: %s\n' "$OUT_DIR"
printf 'Build concurrency: %s\n' "$ART_ARC_JOBS"
targets=()
if [[ $phase == build || $phase == prepare-all ]]; then targets+=(build-art-host); fi
if [[ $phase != build ]]; then
  run_test=${ART_ARC_RUN_TEST:-001-HelloWorld}
  [[ $run_test =~ ^[0-9]*([0-9][0-9])- ]] || art_arc_die 'Run-test name must start with a numeric shard.'
  shard=${BASH_REMATCH[1]}
  targets+=(test-art-host-gtest-dependencies-art_runtime_tests32
    test-art-host-gtest-dependencies-art_runtime_tests64
    test-art-host-run-test-dependencies "art-run-test-host-data-shard$shard")
fi
m -j"$ART_ARC_JOBS" "${targets[@]}"
if [[ $phase != build ]]; then
  [[ -n ${ART_ARC_NATIVE_RECORD:-} ]] || art_arc_die 'Missing native execution record directory.'
  # The test container uses this actual build configuration without invoking
  # Soong against its read-only boot-image overlay.
  unset ART_TOOLS_BUILD_VAR_CACHE
  python3 -c 'import sys; sys.path.insert(0, "art/tools/build"); import var_cache; var_cache._dump_cache()' \
    > "$ART_ARC_NATIVE_RECORD/run-test-build-vars.txt"
fi
set -u
printf 'Host %s completed at %s\n' "$phase" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
