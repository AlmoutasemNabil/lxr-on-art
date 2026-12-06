#!/usr/bin/env bash
# Resume this Mac's case-sensitive checkout without accidentally fetching full
# history for a repository whose first shallow fetch was interrupted.
set -euo pipefail
tools_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(dirname "$tools_dir")
if [[ -f $project_dir/results/DOWNLOADS_PAUSED ]]; then
  echo 'Downloads are paused at the user’s request; no source fetch started.' >&2
  exit 1
fi
source_dir=${ART_ARC_SOURCE:-<AOSP_ROOT>}
repo_launcher="$tools_dir/vendor/git-repo/repo"
[[ -f $repo_launcher && -e $source_dir/.repo/manifest.xml ]] || {
  echo 'Existing repo launcher and source checkout are required.' >&2; exit 1;
}
cd "$source_dir"
resume_once() {
  python3 "$repo_launcher" manifest -o "$project_dir/results/effective-host-manifest.xml" || return
  python3 "$tools_dir/repair-incomplete-shallow.py" "$source_dir" \
    "$project_dir/results/effective-host-manifest.xml" || return
  python3 "$repo_launcher" sync -c -j"${ART_ARC_JOBS:-4}" \
    --no-tags --no-clone-bundle --optimized-fetch --fail-fast --verbose
}
for attempt in 1 2 3; do
  printf '%s source sync attempt %s/3\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$attempt"
  if resume_once; then exit 0; fi
  if [[ $attempt != 3 ]]; then sleep 5; fi
done
echo 'Source sync failed after three attempts; completed repositories were preserved.' >&2
exit 1
