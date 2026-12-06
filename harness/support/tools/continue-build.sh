#!/usr/bin/env bash
# Continue the specific source/toolchain job through baseline validation.
# --source-ready skips fetching after an already successful source sync.
# Optional PID arguments refer to already-running sync and image-build jobs.
# No phone flashing, publishing, forced git resets, or paid services.
set -Eeuo pipefail
source_ready=false
if [[ ${1:-} == --source-ready ]]; then
  source_ready=true
  shift
fi
tools_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(dirname "$tools_dir")
if [[ -f $project_dir/results/DOWNLOADS_PAUSED ]]; then
  echo 'Downloads are paused at the user’s request; no pipeline started.' >&2
  exit 1
fi
source_dir=${ART_ARC_SOURCE:-<AOSP_ROOT>}
image=${ART_ARC_IMAGE:-android-arc-build:2026-11-11}
status_file="$project_dir/results/pipeline-status.txt"
mkdir -p "$project_dir/logs" "$project_dir/results"
pipeline_lock="$project_dir/results/pipeline.lock"
if ! mkdir "$pipeline_lock" 2>/dev/null; then
  printf 'A pipeline lock already exists: %s\n' "$pipeline_lock" >&2
  exit 1
fi
printf '%s\n' "$$" > "$pipeline_lock/pid"
printf '%s\n' "$$" > "$project_dir/results/pipeline.pid"
finish() {
  local status=$?
  trap - EXIT
  if (( status != 0 )); then
    printf '%s failed (exit %s); inspect logs/continue-build.log\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$status" > "$status_file"
  fi
  # Only remove this script's own two bookkeeping entries.
  rm -f "$pipeline_lock/pid"
  rmdir "$pipeline_lock"
  exit "$status"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
phase() {
  printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" | tee "$status_file"
}
for pid in "$@"; do
  [[ $pid =~ ^[1-9][0-9]*$ ]] || { echo 'PID arguments must be positive integers' >&2; exit 1; }
  started=$(ps -p "$pid" -o lstart= 2>/dev/null || true)
  if [[ -n $started ]]; then
    phase "waiting for existing setup process $pid"
    while [[ $(ps -p "$pid" -o lstart= 2>/dev/null || true) == "$started" ]]; do
      sleep 10
    done
  fi
done
[[ -d $source_dir/.repo ]] || { echo 'Source volume/repo is missing; refusing a new checkout elsewhere' >&2; exit 1; }
phase 'checking Linux toolchain image'
if ! docker image inspect "$image" >/dev/null 2>&1; then
  docker build --build-arg "ART_ARC_UID=$(id -u)" --build-arg "ART_ARC_GID=$(id -g)" \
    -f "$tools_dir/Dockerfile.art-build" -t "$image" "$tools_dir"
fi
docker image inspect "$image" > "$project_dir/results/build-image.json"
if [[ $source_ready == true ]]; then
  phase 'using completed source sync; build step will record revisions and local changes'
else
  phase 'completing and locking reduced ART source checkout'
  bash "$tools_dir/run-art-container.sh" sync
fi
phase 'building baseline ART and running runtime tests'
if [[ -n $(git -C "$source_dir/art" status --porcelain) ]]; then
  echo 'ART has local changes; refusing to label a modified tree as baseline.' >&2
  exit 1
fi
bash "$tools_dir/run-art-container.sh" all
phase 'running baseline host ART workload suite'
bash "$tools_dir/run-art-container.sh" benchmark
phase 'baseline validated; applying diagnostic-only research patch'
patch="$project_dir/patches/0001-art-reference-graph-census.patch"
shasum -a 256 "$patch" > "$project_dir/results/diagnostic-patch-sha256.txt"
if git -C "$source_dir/art" apply --check "$patch"; then
  git -C "$source_dir/art" apply "$patch"
elif git -C "$source_dir/art" apply --reverse --check "$patch"; then
  printf 'Exact diagnostic patch is already present.\n'
else
  echo 'Diagnostic patch does not apply cleanly; preserving source and stopping.' >&2
  exit 1
fi
phase 'building and testing ART heap diagnostic'
bash "$tools_dir/run-art-container.sh" diagnostic
phase 'complete: baseline and diagnostic validated; ARC collector integration remains research work'
