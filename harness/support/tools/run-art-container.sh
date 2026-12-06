#!/usr/bin/env bash
# Host wrapper. Usage: sync|build|test|all|lock|benchmark|diagnostic|observer|root-adapter|semantics|references|shell
# Source mount must already exist on a case-sensitive filesystem.
set -Eeuo pipefail
trap 'art_arc_status=$?; printf "ERROR: %s:%s exited %s\n" "${BASH_SOURCE[0]}" "$LINENO" "$art_arc_status" >&2; exit "$art_arc_status"' ERR
tool_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ART_ARC_WORK=${ART_ARC_WORK:-$(dirname "$tool_dir")}
ART_ARC_SOURCE=${ART_ARC_SOURCE:-<AOSP_ROOT>}
ART_ARC_IMAGE=${ART_ARC_IMAGE:-android-arc-build:2026-11-11}
[[ -d $ART_ARC_SOURCE ]] || { printf 'Source mount is missing: %s\n' "$ART_ARC_SOURCE" >&2; exit 1; }
[[ $# == 1 ]] || { printf 'Usage: %s sync|build|test|all|lock|benchmark|diagnostic|observer|root-adapter|semantics|references|shell\n' "$0" >&2; exit 1; }
container_cmd=()
native_phase=
native_modules=()
# Keep this array nonempty: macOS Bash 3.2 treats an empty array expansion as
# unbound under nounset, including an explicitly initialized empty array.
# Soong's finder cache identifies its filesystem view by username@hostname.
# A random Docker hostname invalidates that cache on every new invocation.
docker_args=(run --rm --hostname androidarc-build)
case "$1" in
  sync) container_cmd=(bash /work/tools/sync-art.sh) ;;
  build) container_cmd=(bash /work/tools/build-host-art.sh build) ;;
  test|all)
    native_phase=baseline
    native_modules=(art_runtime_tests)
    if [[ $1 == all ]]; then build_phase=prepare-all; else build_phase=prepare-tests; fi
    container_cmd=(bash /work/tools/build-host-art.sh "$build_phase")
    ;;
  lock) container_cmd=(bash /work/tools/lock-manifest.sh) ;;
  benchmark) container_cmd=(bash /work/tools/run-host-benchmarks.sh) ;;
  diagnostic)
    ART_ARC_LABEL=${ART_ARC_LABEL:-rc-census}
    ART_ARC_OUT_LABEL=${ART_ARC_OUT_LABEL-baseline}
    native_phase=diagnostic
    native_modules=(art_rc_graph_tests art_rc_snapshot_tests)
    container_cmd=(bash /work/tools/build-diagnostic.sh build)
    ;;
  observer)
    native_phase=observer
    native_modules=(art_runtime_tests)
    container_cmd=(bash /work/tools/build-store-observer.sh build)
    ;;
  root-adapter)
    ART_ARC_LABEL=${ART_ARC_LABEL:-rc-root-adapter}
    ART_ARC_OUT_LABEL=${ART_ARC_OUT_LABEL-baseline}
    native_phase=root-adapter
    native_modules=(art_rc_root_adapter_tests)
    container_cmd=(bash /work/tools/build-root-adapter.sh build)
    ;;
  semantics) container_cmd=(bash /work/tools/check-java-semantics.sh host) ;;
  references) container_cmd=(bash /work/tools/check-reference-semantics.sh host) ;;
  shell) container_cmd=(bash); docker_args+=(-it) ;;
  *) printf 'Unknown command: %s\n' "$1" >&2; exit 1 ;;
esac
env_args=(-e "ART_ARC_JOBS=${ART_ARC_JOBS:-4}" -e "ART_ARC_LABEL=${ART_ARC_LABEL:-baseline}")
for art_arc_var in ART_ARC_MANIFEST_REV ART_ARC_RUN_TEST ART_ARC_LOCK ART_ARC_REPEATS ART_ARC_BASELINE_SOURCE_RECORD ART_ARC_OUT_LABEL ART_ARC_OBSERVER_DEX ART_ARC_OBSERVER_TIMEOUT; do
  if [[ -n ${!art_arc_var:-} ]]; then env_args+=(-e "$art_arc_var=${!art_arc_var}"); fi
done
# Do not expose the sparsebundle backing /src through /work as well. Keep
# persistent mounts explicit and copy tools to private container memory before
# executing them: replacing a host script can invalidate Bash's open virtiofs
# descriptor even after an atomic rename. Nested scripts use the same snapshot.
[[ -d $ART_ARC_WORK/tools ]] || { echo 'Missing tools directory.' >&2; exit 1; }
mount_args=(--mount "type=bind,src=$ART_ARC_SOURCE,dst=/src"
            --tmpfs /work:rw,mode=1777
            --mount "type=bind,src=$ART_ARC_WORK/tools,dst=/tool-source,readonly")
for directory in results logs patches benchmarks; do
  [[ -d $ART_ARC_WORK/$directory ]] || { echo "Missing workspace directory: $directory" >&2; exit 1; }
  mount_args+=(--mount "type=bind,src=$ART_ARC_WORK/$directory,dst=/work/$directory")
done
container_bootstrap='
    set -euo pipefail
    cp -R /tool-source /work/tools
    mkdir -p /work/results/tool-snapshots
    snapshot=$(mktemp /work/results/tool-snapshots/tools-XXXXXXXX.tar.gz)
    tar -C /work -czf "$snapshot" tools
    sha256sum "$snapshot" > "$snapshot.sha256"
    printf "Container tool snapshot: %s\n" "$snapshot"
    exec "$@"
  '
if [[ -n $native_phase ]]; then
  label=${ART_ARC_LABEL:-baseline}
  output_label=${ART_ARC_OUT_LABEL:-$label}
  [[ $native_phase != baseline || $output_label == "$label" ]] || {
    echo 'Baseline native tests require an output directory matching their label.' >&2; exit 1;
  }
  [[ $label =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $output_label =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || {
    echo 'Invalid native-test output label.' >&2; exit 1;
  }
  native_record=$(mktemp -d "$ART_ARC_WORK/results/$label-native-tests-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXXXX")
  native_record_linux="/work/results/$(basename "$native_record")"
  native_out="/src/out/$output_label"
  env_args+=(-e "ART_ARC_GTEST_RUN_DIR=$native_record_linux/gtest-runs"
    -e "ART_ARC_PHASE_RECORD_DIR=$native_record_linux/observer"
    -e "ART_ARC_NATIVE_RECORD=$native_record_linux" -e "ART_ARC_NATIVE_OUT=$native_out")
  # Building and test execution are distinct stages. CommonRuntimeTest strips
  # /src from DEX locations, unlike the images produced for an absolute OUT_DIR.
  # Generate matching test-only images without changing the installed originals.
  native_build='
    set -euo pipefail
    "$@"
    python3 /work/tools/host_gtest.py generate --source-root /src \
      --out-dir "$ART_ARC_NATIVE_OUT" --record-dir "$ART_ARC_NATIVE_RECORD/gtest-images"
  '
  docker "${docker_args[@]}" --init "${mount_args[@]}" "${env_args[@]}" \
    "$ART_ARC_IMAGE" bash -c "$container_bootstrap" androidarc-bootstrap \
    bash -c "$native_build" androidarc-native-build "${container_cmd[@]}"
  [[ -s $native_record/gtest-images/images.json && -d $native_record/gtest-images/generated/javalib ]] || {
    echo 'The test-only image generation did not finish.' >&2; exit 1;
  }
  native_run=(python3 /work/tools/host_gtest.py run --source-root /src --out-dir "$native_out"
    --images-record "$native_record_linux/gtest-images/images.json"
    --record-dir "$native_record_linux/gtest-runs" --jobs "${ART_ARC_GTEST_JOBS:-4}")
  for module in "${native_modules[@]}"; do native_run+=(--module "$module"); done
  if [[ $native_phase == baseline ]]; then native_run+=(--run-test "${ART_ARC_RUN_TEST:-001-HelloWorld}"); fi
  docker "${docker_args[@]}" --init --workdir /src "${mount_args[@]}" \
    --mount "type=bind,src=$native_record/gtest-images/generated/javalib,dst=$native_out/host/linux-x86/apex/art_boot_images/javalib,readonly" \
    "${env_args[@]}" "$ART_ARC_IMAGE" bash -c "$container_bootstrap" androidarc-bootstrap "${native_run[@]}"
  # Java/JNI fixtures use the original absolute-location images again.
  case "$native_phase" in
    baseline) fixture_cmd=(bash /work/tools/check-java-semantics.sh host) ;;
    diagnostic) fixture_cmd=(bash /work/tools/build-diagnostic.sh fixtures) ;;
    observer) fixture_cmd=(bash /work/tools/build-store-observer.sh fixtures) ;;
    root-adapter) fixture_cmd=(bash /work/tools/build-root-adapter.sh verify) ;;
  esac
  docker "${docker_args[@]}" --init "${mount_args[@]}" "${env_args[@]}" \
    "$ART_ARC_IMAGE" bash -c "$container_bootstrap" androidarc-bootstrap "${fixture_cmd[@]}"
  printf '%s\n' "$native_record_linux" > "$ART_ARC_WORK/results/latest-$label-native-tests-path.txt"
  printf 'Native build and requested validation phases completed: %s\n' "$native_record"
  exit 0
fi
if [[ $1 != benchmark || ${ART_ARC_LABEL:-baseline} != baseline ]]; then
  exec docker "${docker_args[@]}" --init "${mount_args[@]}" \
    "${env_args[@]}" "$ART_ARC_IMAGE" bash -c "$container_bootstrap" \
    androidarc-bootstrap "${container_cmd[@]}"
fi

# This happens before continue-build.sh can apply any patch. APFS clonefile on
# the host preserves the baseline cheaply; a fresh container then runs that
# copy read-only at its original pathname, preserving boot-image DEX locations.
docker "${docker_args[@]}" --init "${mount_args[@]}" \
  "${env_args[@]}" "$ART_ARC_IMAGE" bash -c "$container_bootstrap" \
  androidarc-bootstrap "${container_cmd[@]}"
preserve_args=(prepare --source-root "$ART_ARC_SOURCE" --work-root "$ART_ARC_WORK"
  --image-id "$(docker image inspect --format '{{.Id}}' "$ART_ARC_IMAGE")")
if [[ -n ${ART_ARC_BASELINE_SOURCE_RECORD:-} ]]; then
  preserve_args+=(--source-record "$ART_ARC_BASELINE_SOURCE_RECORD")
fi
metadata=$(python3 "$tool_dir/preserve-host-art.py" "${preserve_args[@]}")
record_relative=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["record_relative_to_work"])' "$metadata")
snapshot_relative=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["snapshot_relative_to_source"])' "$metadata")
verify_mount_args=(--mount "type=bind,src=$ART_ARC_SOURCE,dst=/src,readonly"
  --mount "type=bind,src=$ART_ARC_SOURCE/$snapshot_relative,dst=/src/out/baseline/host/linux-x86,readonly"
  --tmpfs /work:rw,mode=1777
  --mount "type=bind,src=$ART_ARC_WORK/tools,dst=/tool-source,readonly"
  --mount "type=bind,src=$ART_ARC_WORK/results,dst=/work/results")
docker "${docker_args[@]}" --init --workdir /src "${verify_mount_args[@]}" \
  "$ART_ARC_IMAGE" bash -c "$container_bootstrap" androidarc-bootstrap \
  python3 /work/tools/preserve-host-art.py verify \
  --metadata "/work/$record_relative/metadata.json" \
  --mounted-tree /src/out/baseline/host/linux-x86
python3 - "$metadata" "$ART_ARC_WORK/results/preserved-baseline.json" <<'PY'
import hashlib, json, pathlib, sys
metadata, pointer = map(pathlib.Path, sys.argv[1:])
record = json.loads(metadata.read_text())
verified = json.loads((metadata.parent / 'verified.json').read_text())
digest = hashlib.sha256(metadata.read_bytes()).hexdigest()
if verified['metadata_sha256'] != digest or not verified['results']:
    raise SystemExit('No verified baseline archive; refusing to continue')
temporary = pointer.with_suffix('.json.tmp')
temporary.write_text(json.dumps({
    'record_relative_to_work': record['record_relative_to_work'],
    'metadata_sha256': digest,
}, indent=2) + '\n')
temporary.replace(pointer)
print('Baseline preserved and executed read-only:', metadata.parent)
PY
