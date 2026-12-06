#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Native Android portability check. This does not replace or modify ART.
set -euo pipefail

workspace=$(cd "$(dirname "$0")/.." && pwd)
sdk=${ANDROID_SDK_ROOT:-"$HOME<ANDROID_SDK>/sdk"}
ndk=${ANDROID_NDK_HOME:-"$sdk/ndk/25.2.9519653"}
serial=emulator-5556
expected_avd=AndroidARC_Stock_API37
adb="$sdk/platform-tools/adb"
clang="$ndk/toolchains/llvm/prebuilt/darwin-x86_64/bin/x86_64-linux-android26-clang++"
source_dir="$workspace/experimental/deferred-rc"
build_dir="$source_dir/build/android-x86_64"
result_dir=${ART_ARC_NATIVE_RESULT_DIR:-"$workspace/results/native-android-core"}
remote_dir=/data/local/tmp/android-arc-core

for executable in "$adb" "$clang"; do
  if [[ ! -x "$executable" ]]; then
    echo "Missing installed executable: $executable" >&2
    exit 1
  fi
done
if [[ $("$adb" -s "$serial" get-state) != device ]]; then
  echo "The isolated emulator $serial is not available." >&2
  exit 1
fi
actual_avd=$("$adb" -s "$serial" emu avd name | tr -d '\r' | head -n 1)
if [[ "$actual_avd" != "$expected_avd" ]]; then
  echo "Refusing emulator $serial: expected $expected_avd, got $actual_avd" >&2
  exit 1
fi
abi=$("$adb" -s "$serial" shell getprop ro.product.cpu.abi | tr -d '\r')
if [[ "$abi" != x86_64 ]]; then
  echo "Expected x86_64 emulator; got $abi" >&2
  exit 1
fi

mkdir -p "$build_dir" "$result_dir"
printf 'result=RUNNING\n' > "$result_dir/status.txt"
trap 'failure_status=$?; printf "result=FAIL\nexit_code=%s\n" "$failure_status" > "$result_dir/status.txt"; exit "$failure_status"' ERR
{
  date -u '+started_utc=%Y-%m-%dT%H:%M:%SZ'
  printf 'validation=native C++ RC core portability; not ART collector integration\n'
  printf 'serial=%s\navd=%s\nabi=%s\n' "$serial" "$actual_avd" "$abi"
  printf 'compiler_driver=%s\n' "$clang"
  printf 'requested_target=x86_64-linux-android26\n'
  printf 'sanitizers=not enabled for Android; host ASan/UBSan results are separate\n'
  cat "$ndk/source.properties"
  "$clang" --version
  "$adb" -s "$serial" shell getprop ro.build.fingerprint
  "$adb" -s "$serial" shell getprop ro.build.version.sdk
  "$adb" -s "$serial" shell uname -a
} > "$result_dir/environment.txt"

{
  set -x
  "$clang" -std=c++20 -O2 -g -Wall -Wextra -Wpedantic -Werror \
    -static-libstdc++ -pthread -I"$source_dir/include" \
    "$source_dir/src/heap.cc" "$source_dir/tests/heap_test.cc" \
    -o "$build_dir/deferred_rc_tests"
  "$clang" -std=c++20 -O2 -g -Wall -Wextra -Wpedantic -Werror \
    -static-libstdc++ -pthread -I"$source_dir/include" \
    "$source_dir/src/heap.cc" "$source_dir/tests/allocation_failure_test.cc" \
    -o "$build_dir/deferred_rc_fault_tests"
  set +x
} > "$result_dir/build.log" 2>&1

shasum -a 256 "$build_dir/deferred_rc_tests" "$build_dir/deferred_rc_fault_tests" \
  > "$result_dir/binaries.sha256"
shasum -a 256 "$source_dir/include/deferred_rc/heap.h" "$source_dir/src/heap.cc" \
  "$source_dir/tests/heap_test.cc" "$source_dir/tests/allocation_failure_test.cc" \
  > "$result_dir/sources.sha256"
"$ndk/toolchains/llvm/prebuilt/darwin-x86_64/bin/llvm-readelf" -h -d \
  "$build_dir/deferred_rc_tests" > "$result_dir/binary-format.txt"

{
  set -x
  "$adb" -s "$serial" shell mkdir -p "$remote_dir"
  "$adb" -s "$serial" push "$build_dir/deferred_rc_tests" "$remote_dir/"
  "$adb" -s "$serial" push "$build_dir/deferred_rc_fault_tests" "$remote_dir/"
  "$adb" -s "$serial" shell chmod 755 \
    "$remote_dir/deferred_rc_tests" "$remote_dir/deferred_rc_fault_tests"
  "$adb" -s "$serial" shell "$remote_dir/deferred_rc_tests"
  "$adb" -s "$serial" shell "$remote_dir/deferred_rc_fault_tests"
  set +x
} 2>&1 | tee "$result_dir/run.log"

{
  date -u '+finished_utc=%Y-%m-%dT%H:%M:%SZ'
  printf 'result=PASS\n'
  printf 'scope=Android x86_64 native portability; no ART replacement or Java ARC\n'
} > "$result_dir/status.txt"
trap - ERR
