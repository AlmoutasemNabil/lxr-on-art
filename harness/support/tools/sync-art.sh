#!/usr/bin/env bash
# Initializes/syncs only the upstream ART module manifest. Existing local edits
# are never force-reset. Set ART_ARC_LOCK to replay a normalized locked manifest.
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/art-common.sh"
art_arc_check
if [[ -f $ART_ARC_WORK/results/DOWNLOADS_PAUSED ]]; then
  art_arc_die 'Downloads are paused at the user’s request; no source fetch started.'
fi
art_arc_log sync

repo_revision=$(cat /opt/git-repo-revision)
repo_args=(--repo-url=https://gerrit.googlesource.com/git-repo
           "--repo-rev=$repo_revision" --depth=1 --no-clone-bundle
           --no-use-superproject --platform=linux)
if [[ -n ${ART_ARC_LOCK:-} ]]; then
  [[ -f $ART_ARC_LOCK ]] || art_arc_die "Locked manifest does not exist: $ART_ARC_LOCK"
  [[ ! -e .repo ]] || art_arc_die 'Replay a lock in a fresh source directory; existing checkout was preserved.'
  repo init "${repo_args[@]}" --standalone-manifest \
    -u "file://$(realpath "$ART_ARC_LOCK")" </dev/null
elif [[ ! -e .repo/manifest.xml ]]; then
  repo init "${repo_args[@]}" \
    -u https://android.googlesource.com/platform/manifest \
    -b "${ART_ARC_MANIFEST_REV:-master-art}" </dev/null
else
  printf 'Existing repo checkout detected; preserving its manifest configuration.\n'
fi

# Keep the initial host scope reproducible and avoid RISC-V VM binary downloads.
# A replayed lock is authoritative; never override its project revisions.
if [[ -z ${ART_ARC_LOCK:-} && ! -e .repo/local_manifests/arc-host-only.xml ]]; then
  mkdir -p .repo/local_manifests
  cp "$ART_ARC_WORK/tools/host-only-manifest.xml" .repo/local_manifests/arc-host-only.xml
fi

# Repo treats an existing Git directory without shallow metadata as an
# intentionally unshallowed repository, even after an interrupted first fetch.
# Repair only ref-empty incomplete initializations with real shallow fetches.
effective_manifest=$(mktemp "$ART_ARC_WORK/results/.sync-manifest.XXXXXX")
repo manifest -o "$effective_manifest"
python3 "$ART_ARC_WORK/tools/repair-incomplete-shallow.py" "$ART_ARC_SOURCE" "$effective_manifest"
rm -f "$effective_manifest"

# -c fetches the selected revision only; no force-sync/reset/clean is used.
repo sync -c -j"$ART_ARC_JOBS" --no-tags --no-clone-bundle --optimized-fetch --fail-fast
bash "$ART_ARC_WORK/tools/lock-manifest.sh"
printf 'Source sync completed.\n'
