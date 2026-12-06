#!/usr/bin/env bash
# Native ART validation for the second research patch; requires a distinct label.
# --validate-output FILE and --self-test-validator need only Python, not Linux/ART.

validate_observer_output() {
  python3 - "$1" <<'PY'
import copy
import json
from pathlib import Path
import sys

PASS_LINE = 'PASS ART interpreter store observer fixtures'
EXPECTED = {
    'schema': 1,
    'record': 'art_rc_store_fixture',
    'complete': True,
    'collector_changed': False,
    'scope': 'private_reference_array_fixture',
    'watched_slots': 6,
    'writes': 2002,
    'dirty_slots': 2,
    'cancelled_slots': 0,
    'net_retains': 1,
    'net_releases': 1,
    'count_scope': 'watched_slots_only',
    'count_replay_valid': True,
    'counted_targets': 4,
    'initial_incoming_references': 5,
    'final_incoming_references': 5,
}
INVALIDATED = {
    'schema': 1,
    'record': 'art_rc_store_fixture',
    'complete': False,
    'collector_changed': False,
    'error_code': 8,
    'gc_invalidated': True,
}

def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON field: {key}')
        result[key] = value
    return result

def bad_constant(value):
    raise ValueError(f'non-finite JSON value: {value}')

def verify_text(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != 3 or lines[-1] != PASS_LINE:
        raise ValueError('expected exactly two JSON records followed by the exact PASS line')
    records = [json.loads(line, object_pairs_hook=unique_object, parse_constant=bad_constant)
               for line in lines[:2]]
    success, invalidated = records
    if type(success) is not dict or set(success) != set(EXPECTED):
        raise ValueError('missing or unexpected successful-observation fields')
    for key, value in EXPECTED.items():
        if type(success[key]) is not type(value) or success[key] != value:
            raise ValueError(f'incorrect successful-observation field: {key}')
    if type(invalidated) is not dict or set(invalidated) != set(INVALIDATED):
        raise ValueError('missing or unexpected GC-invalidation fields')
    for key, value in INVALIDATED.items():
        if key == 'error_code':
            # First-error-wins may record another failure before GC is noticed.
            if type(invalidated[key]) is not int or not 1 <= invalidated[key] <= 9:
                raise ValueError('invalid rejection error code')
        elif type(invalidated[key]) is not type(value) or invalidated[key] != value:
            raise ValueError(f'incorrect GC-invalidation field: {key}')
    return records

def render(first=EXPECTED, second=INVALIDATED, tail=PASS_LINE):
    return json.dumps(first) + '\n' + json.dumps(second) + '\n' + tail + '\n'

def self_test():
    verify_text(render())
    earlier_error = dict(INVALIDATED, error_code=4)
    verify_text(render(second=earlier_error))
    invalid = []
    for field, value in [('writes', 2001), ('watched_slots', 5), ('counted_targets', 3),
                         ('final_incoming_references', 4), ('schema', True),
                         ('count_replay_valid', False), ('collector_changed', True),
                         ('count_scope', 'whole_heap'), ('net_retains', '1')]:
        invalid.append(render(dict(EXPECTED, **{field: value})))
    missing = copy.deepcopy(EXPECTED)
    del missing['count_replay_valid']
    invalid.append(render(missing))
    invalid.append(render(dict(EXPECTED, invented_metric=0)))
    for field, value in [('complete', True), ('gc_invalidated', False),
                         ('error_code', 0), ('error_code', 10), ('error_code', True)]:
        invalid.append(render(second=dict(INVALIDATED, **{field: value})))
    invalid.extend([
        render(tail='PASS'),
        render().replace(PASS_LINE, ''),
        render() + '{}\n',
        json.dumps(EXPECTED) + '\n' + PASS_LINE + '\n',
        '[]\n' + json.dumps(INVALIDATED) + '\n' + PASS_LINE,
        render().replace('"writes": 2002', '"writes": 2002, "writes": 2002'),
        render().replace('"writes": 2002', '"writes": NaN'),
        render().replace('"writes": 2002', '"writes": 2002.0'),
        render()[:-len(PASS_LINE)-2],
    ])
    for index, text in enumerate(invalid):
        try:
            verify_text(text)
        except (ValueError, TypeError):
            continue
        raise AssertionError(f'invalid output accepted: negative case {index}')
    print(f'PASS observer JSON validator: 2 positive and {len(invalid)} negative cases')

try:
    if sys.argv[1] == '--self-test':
        self_test()
    else:
        verify_text(Path(sys.argv[1]).read_text())
        print('Verified interpreter store fixture: exact counts, GC rejection, and PASS marker')
except (OSError, ValueError, TypeError) as error:
    raise SystemExit(f'Invalid ART store-observer output: {error}') from error
PY
}

case ${1:-} in
  --validate-output)
    [[ $# == 2 ]] || { echo 'Usage: build-store-observer.sh --validate-output FILE' >&2; exit 2; }
    validate_observer_output "$2"
    exit $?
    ;;
  --self-test-validator)
    [[ $# == 1 ]] || { echo 'Unexpected validator arguments' >&2; exit 2; }
    validate_observer_output --self-test
    exit $?
    ;;
esac
phase=${1:-}
[[ $# == 1 && ( $phase == build || $phase == fixtures ) ]] || {
  echo 'Usage: build-store-observer.sh build|fixtures (run through the host wrapper)' >&2; exit 2;
}
[[ -n ${ART_ARC_LABEL:-} && $ART_ARC_LABEL != baseline ]] || {
  echo 'Set ART_ARC_LABEL=rc-observer or another explicit non-baseline label.' >&2
  exit 2
}

observer_tool_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
observer_script_path="$observer_tool_dir/$(basename -- "${BASH_SOURCE[0]}")"
source "$observer_tool_dir/art-common.sh"
art_arc_check
art_arc_log store-observer
[[ -f art/runtime/rc_store_observer.h && -f art/tools/rc-store-experiment/Android.bp ]] ||
  art_arc_die 'Apply the second store-observer research patch before running this helper.'
[[ -f build/envsetup.sh ]] || art_arc_die 'The reduced ART source checkout is incomplete.'

art_arc_set_output
observer_expected_out=$OUT_DIR

[[ -n ${ART_ARC_PHASE_RECORD_DIR:-} ]] || art_arc_die 'Missing shared observer phase record directory.'
observer_dir=$ART_ARC_PHASE_RECORD_DIR
if [[ $phase == fixtures ]]; then
  [[ -f $observer_dir/status.json && -n ${ART_ARC_GTEST_RUN_DIR:-} ]] ||
    art_arc_die 'The observer build phase and native test records are required.'
fi
mkdir -p "$observer_dir"
observer_write_status() {
  python3 - "$observer_dir/status.json" "$1" "$2" "${3:-0}" <<'PY'
import json
from pathlib import Path
import sys
path = Path(sys.argv[1])
temporary = path.with_suffix('.json.tmp')
temporary.write_text(json.dumps({
    'phase': sys.argv[2],
    'runtime_verified': sys.argv[3] == 'true',
    'exit_code': int(sys.argv[4]),
    'scope': 'private_reference_array_fixture; watched_slots_only',
    'collector_changed': False,
    'performance_improvement_demonstrated': False,
}, indent=2) + '\n')
temporary.replace(path)
PY
}
trap 'observer_exit=$?; if [[ $observer_exit != 0 ]]; then observer_write_status failed false "$observer_exit" || :; fi' EXIT
observer_write_status preparing false
printf '%s\n' "$observer_dir" > "$ART_ARC_WORK/results/latest-art-store-observer-attempt-path.txt"
printf '%s\n' "$ART_ARC_LOG" > "$observer_dir/build-log-path.txt"
cp "$observer_script_path" "$observer_dir/build-store-observer.sh"
if [[ ${ART_ARC_OUT_LABEL:-$ART_ARC_LABEL} != "$ART_ARC_LABEL" ]]; then
  cp "$ART_ARC_WORK/results/preserved-baseline.json" "$observer_dir/preserved-baseline.json"
fi
if [[ -n ${ART_ARC_BASELINE_SOURCE_RECORD:-} ]]; then
  observer_source_args=()
  if [[ -f art/tools/rc-experiment/Android.bp ]]; then
    observer_source_args+=(--art-patch "$ART_ARC_WORK/patches/0001-art-reference-graph-census.patch")
  fi
  observer_source_args+=(--art-patch "$ART_ARC_WORK/patches/0002-art-reference-store-observer.patch")
  python3 "$ART_ARC_WORK/tools/verify-prior-source-record.py" \
    "$ART_ARC_SOURCE" "$ART_ARC_WORK/results/$ART_ARC_BASELINE_SOURCE_RECORD" \
    "${observer_source_args[@]}"
else
  bash "$ART_ARC_WORK/tools/lock-manifest.sh"
fi

# Pin the exact source and inputs used; repo manifests omit untracked file contents.
git -C art rev-parse HEAD > "$observer_dir/art-commit.txt"
git -C art status --porcelain=v1 > "$observer_dir/art-status.txt"
git -C art diff --binary HEAD > "$observer_dir/art-changes.diff"
tar -C art -czf "$observer_dir/observer-source.tar.gz" \
  build/art.go runtime/Android.bp runtime/mirror/object-inl.h \
  runtime/rc_store_observer.h runtime/rc_store_observer.cc runtime/rc_store_log.h \
  runtime/rc_store_replay.h runtime/rc_store_fixture_policy.h runtime/rc_store_log_test.cc \
  tools/rc-store-experiment
sha256sum "$observer_dir/observer-source.tar.gz" > "$observer_dir/source-archive-sha256.txt"

prepared_dex=${ART_ARC_OBSERVER_DEX:-"$ART_ARC_WORK/results/store-observer/fixture/dex/classes.dex"}
[[ -s $prepared_dex ]] || art_arc_die "Prepared fixture DEX is missing: $prepared_dex"
cp "$prepared_dex" "$observer_dir/fixture.dex"
cp art/tools/rc-store-experiment/RcStoreFixture.java "$observer_dir/RcStoreFixture.java"
sha256sum "$observer_dir/fixture.dex" "$observer_dir/RcStoreFixture.java" \
  > "$observer_dir/input-sha256.txt"
printf '%s\n' "$prepared_dex" > "$observer_dir/input-dex-origin.txt"

# Set the compile-time observer opt-in BEFORE sourcing/selecting AOSP build state.
export ART_ENABLE_RC_STORE_OBSERVER=true
export SOONG_ALLOW_MISSING_DEPENDENCIES=true
set +u
source build/envsetup.sh
banchan com.android.art x86_64
unset TARGET_BUILD_APPS
export TARGET_BUILD_UNBUNDLED=true
printf 'Host ART configuration: TARGET_BUILD_APPS unset; TARGET_BUILD_UNBUNDLED=true\n'
[[ $OUT_DIR == "$observer_expected_out" ]] ||
  art_arc_die 'AOSP setup changed the isolated output directory unexpectedly.'
if [[ $phase == build ]]; then
  observer_write_status building false
  m -j"$ART_ARC_JOBS" build-art-host libart_rc_store_fixtured-host \
    test-art-host-gtest-dependencies-art_runtime_tests32 \
    test-art-host-gtest-dependencies-art_runtime_tests64
  observer_write_status built false
  exit 0
fi
observer_write_status native-tests false
cp "$ART_ARC_GTEST_RUN_DIR/art_runtime_tests/run-record.json" "$observer_dir/runtime-tests-run-record.json"
python3 "$ART_ARC_WORK/tools/verify-gtest-xml.py" "$OUT_DIR" art_runtime_tests \
  --run-record "$ART_ARC_GTEST_RUN_DIR/art_runtime_tests/run-record.json" \
  | tee "$observer_dir/gtest-validation.txt"
export ANDROID_BUILD_TOP="$ART_ARC_SOURCE"
export ANDROID_HOST_OUT
ANDROID_HOST_OUT=$(get_abs_build_var HOST_OUT)
set -u

# Also require this patch's five test cases, not merely an unrelated passing XML.
python3 - "$OUT_DIR" "$observer_dir" <<'PY'
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET
out, archive = map(Path, sys.argv[1:])
expected = {'CoalescingAndMultiplicity', 'FailClosedSessions', 'SeededReplay',
            'IncomingCountsPreserveMultiplicity', 'StrictFixtureOpcodePolicy'}
records = sorted((out / 'host/linux-x86/obj/PACKAGING/art-host-gtest_intermediates').glob('art_runtime_tests*.xml'))
if not records:
    raise SystemExit('No runtime gtest XML to archive')
for index, path in enumerate(records):
    root = ET.parse(path).getroot()
    executed = {case.get('name') for case in root.findall('.//testcase')
                if case.get('classname') == 'RcStoreLogTest'
                and case.get('status') != 'notrun' and case.get('result') != 'suppressed'
                and case.find('skipped') is None and case.find('failure') is None
                and case.find('error') is None}
    if not expected.issubset(executed):
        raise SystemExit(f'Missing executed store-observer gtests in {path}: {expected-executed}')
    shutil.copy2(path, archive / f'gtest-{index}-{path.name}')
print('Verified and archived the five store-observer native gtests')
PY

launcher="$ANDROID_HOST_OUT/bin/art"
[[ -f $launcher && -x $ANDROID_HOST_OUT/bin/dalvikvm64 ]] ||
  art_arc_die 'Installed host ART launcher/runtime is missing.'
library_file=$(python3 - "$ANDROID_HOST_OUT/nativetest64" <<'PY'
from pathlib import Path
import sys
paths = sorted({path.resolve() for path in Path(sys.argv[1]).rglob('libart_rc_store_fixtured.so')
                if path.is_file()})
if len(paths) != 1:
    raise SystemExit(f'Expected one installed libart_rc_store_fixtured.so, found {paths}')
print(paths[0])
PY
)
sha256sum "$launcher" "$ANDROID_HOST_OUT/bin/dalvikvm64" \
  "$ANDROID_HOST_OUT/lib64/libartd.so" "$library_file" \
  > "$observer_dir/binaries-sha256.txt"
cp "$launcher" "$observer_dir/installed-art-launcher.sh"
boot_flag_text=$(python3 "$ART_ARC_WORK/tools/host_art_boot.py" flags --host-out "$ANDROID_HOST_OUT" --bits 64 --record "$observer_dir/boot-configuration.json")
mapfile -t boot_flags <<< "$boot_flag_text"
export ANDROID_LOG_TAGS='*:w'  # Keep image-fallback errors visible.
printf '%s\n' "$OUT_DIR" > "$observer_dir/output-directory.txt"
printf '%s\n' "$library_file" > "$observer_dir/installed-test-library.txt"
printf '%s\n' 'ART_ENABLE_RC_STORE_OBSERVER=true' 'debug runtime; --64 --no-compile -Xint -Xusejit:false' \
  'Private reference-array accounting validation; no speedup claim.' \
  > "$observer_dir/configuration.txt"

timeout_seconds=${ART_ARC_OBSERVER_TIMEOUT:-300}
[[ $timeout_seconds =~ ^[1-9][0-9]*$ ]] || art_arc_die 'Observer timeout must be a positive integer.'
observer_write_status interpreter-fixture false
printf '%q ' timeout --foreground -k 10s "${timeout_seconds}s" bash "$launcher" \
  --64 --debug --no-compile "${boot_flags[@]}" -Xint -Xusejit:false -cp "$observer_dir/fixture.dex" \
  RcStoreFixture "$library_file" > "$observer_dir/run-command.txt"
printf '\n' >> "$observer_dir/run-command.txt"
timeout --foreground -k 10s "${timeout_seconds}s" bash "$launcher" \
  --64 --debug --no-compile "${boot_flags[@]}" -Xint -Xusejit:false -cp "$observer_dir/fixture.dex" \
  RcStoreFixture "$library_file" > "$observer_dir/fixture.stdout" 2> "$observer_dir/fixture.stderr"
python3 "$ART_ARC_WORK/tools/host_art_boot.py" check-stderr "$observer_dir/fixture.stderr"
validate_observer_output "$observer_dir/fixture.stdout" | tee "$observer_dir/fixture-validation.txt"
observer_write_status complete true
printf '%s\n' "$observer_dir" > "$ART_ARC_WORK/results/latest-art-store-observer-path.txt"
printf 'Native ART store-observer build, native gtests, and interpreter fixture verified: %s\n' "$observer_dir"
printf 'Validation covers watched reference-array slots; ART still owns and collects Java memory.\n'
