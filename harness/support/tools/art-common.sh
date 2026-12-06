#!/usr/bin/env bash
# Shared by scripts run inside the Linux build container.
set -Eeuo pipefail
trap 'art_arc_status=$?; printf "ERROR: %s:%s exited %s\n" "${BASH_SOURCE[0]}" "$LINENO" "$art_arc_status" >&2; exit "$art_arc_status"' ERR

ART_ARC_SOURCE=${ART_ARC_SOURCE:-/src}
ART_ARC_WORK=${ART_ARC_WORK:-/work}
ART_ARC_JOBS=${ART_ARC_JOBS:-4}
ART_ARC_LABEL=${ART_ARC_LABEL:-baseline}

art_arc_die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

art_arc_check() {
  [[ $(uname -s) == Linux ]] || art_arc_die 'Run this script inside the Linux container.'
  [[ $(uname -m) == x86_64 ]] || art_arc_die 'This initial build configuration requires x86_64 Linux.'
  [[ $ART_ARC_JOBS =~ ^[1-9][0-9]*$ ]] || art_arc_die 'ART_ARC_JOBS must be a positive integer.'
  [[ $ART_ARC_LABEL =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || art_arc_die 'ART_ARC_LABEL must be a simple filename component.'
  [[ -d $ART_ARC_SOURCE && -w $ART_ARC_SOURCE ]] || art_arc_die "Source mount is missing or unwritable: $ART_ARC_SOURCE"
  [[ -d $ART_ARC_WORK && -w $ART_ARC_WORK ]] || art_arc_die "Metadata mount is missing or unwritable: $ART_ARC_WORK"
  mkdir -p "$ART_ARC_WORK/logs" "$ART_ARC_WORK/results"
  cd "$ART_ARC_SOURCE"
}

art_arc_log() {
  local phase=$1
  local stamp
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  ART_ARC_LOG="$ART_ARC_WORK/logs/${ART_ARC_LABEL}-${phase}-${stamp}-$$.log"
  exec > >(tee -a "$ART_ARC_LOG") 2>&1
  printf 'Started %s at %s; source=%s; log=%s\n' "$phase" "$stamp" "$ART_ARC_SOURCE" "$ART_ARC_LOG"
}

art_arc_set_output() {
  local output_label=${ART_ARC_OUT_LABEL:-$ART_ARC_LABEL}
  [[ $output_label =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || art_arc_die 'Invalid output-directory label.'
  if [[ $output_label != "$ART_ARC_LABEL" ]]; then
    [[ $ART_ARC_LABEL != baseline ]] || art_arc_die 'A baseline run must use its own output directory.'
    python3 "$ART_ARC_WORK/tools/preserve-host-art.py" reuse \
      --pointer "$ART_ARC_WORK/results/preserved-baseline.json" \
      --source-root "$ART_ARC_SOURCE" --work-root "$ART_ARC_WORK" --out-label "$output_label"
  fi
  export OUT_DIR="$ART_ARC_SOURCE/out/$output_label"
  printf 'Runtime label=%s; mutable build output=%s\n' "$ART_ARC_LABEL" "$OUT_DIR"
}
