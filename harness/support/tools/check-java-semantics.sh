#!/usr/bin/env bash
# Focused compatibility fixtures; neither a collector nor a performance test.
set -euo pipefail
tools_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(dirname "$tools_dir")
out="$project_dir/results/java-semantics"
[[ $# == 1 ]] || { echo 'Usage: check-java-semantics.sh compile|host' >&2; exit 1; }
case "$1" in
  compile)
    art_arc_jdk=${ART_ARC_JDK:-<ANDROID_STUDIO>/Contents/jbr/Contents/Home}
    art_arc_sdk=${ART_ARC_SDK:-$HOME<ANDROID_SDK>/sdk}
    art_arc_build_tools=${ART_ARC_BUILD_TOOLS:-36.0.0}
    mkdir -p "$out/classes" "$out/dex"
    "$art_arc_jdk/bin/javac" --release 11 -d "$out/classes" \
      "$project_dir/benchmarks/java/ArcSemantics.java"
    "$art_arc_jdk/bin/java" -cp "$art_arc_sdk/build-tools/$art_arc_build_tools/lib/d8.jar" \
      com.android.tools.r8.D8 --min-api 26 --output "$out/dex" "$out/classes/"*.class
    shasum -a 256 "$project_dir/benchmarks/java/ArcSemantics.java" "$out/dex/classes.dex" \
      > "$out/input-sha256.txt"
    "$art_arc_jdk/bin/java" -version > "$out/jdk-version.txt" 2>&1
    # Harness sanity only; HotSpot success is not ART validation.
    "$art_arc_jdk/bin/java" -Xms64m -Xmx64m -cp "$out/classes" ArcSemantics \
      > "$out/hotspot-harness-smoke.json"
    printf 'Compiled semantic fixtures; HotSpot harness smoke passed. ART execution still required.\n'
    ;;
  host)
    source "$tools_dir/art-common.sh"
    art_arc_check
    export ANDROID_BUILD_TOP="$ART_ARC_SOURCE"
    export ANDROID_HOST_OUT="$ART_ARC_SOURCE/out/$ART_ARC_LABEL/host/linux-x86"
    [[ -x $ANDROID_HOST_OUT/bin/art && -s $out/dex/classes.dex ]] || \
      art_arc_die 'Build ART and compile the semantics DEX first.'
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    record="$project_dir/results/$ART_ARC_LABEL-java-semantics-$stamp-$$"
    mkdir -p "$record"
    boot_flag_text=$(python3 "$tools_dir/host_art_boot.py" flags --host-out "$ANDROID_HOST_OUT" --bits 64 --record "$record/boot-configuration.json")
    mapfile -t boot_flags <<< "$boot_flag_text"
    export ANDROID_LOG_TAGS='*:w'  # Keep image-fallback errors visible.
    sha256sum "$out/dex/classes.dex" "$ANDROID_HOST_OUT/bin/dalvikvm64" \
      "$ANDROID_HOST_OUT/lib64/libart.so" > "$record/input-runtime-sha256.txt"
    for mode in interpreter jit; do
      runtime_flags=(-Xint)
      if [[ $mode == jit ]]; then runtime_flags=(-Xusejit:true); fi
      timeout --foreground -k 10s 120s bash "$ANDROID_HOST_OUT/bin/art" --64 --no-compile \
        "${boot_flags[@]}" -Xms64m -Xmx64m "${runtime_flags[@]}" -cp "$out/dex/classes.dex" ArcSemantics \
        > "$record/$mode.json" 2> "$record/$mode.stderr"
      python3 "$tools_dir/host_art_boot.py" check-stderr "$record/$mode.stderr"
      python3 - "$record/$mode.json" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    data = json.load(stream)
expected = {'schema': 1, 'suite': 'arc-java-semantics', 'passed': 8, 'vm': 'Dalvik'}
if data != expected:
    raise SystemExit(f'Unexpected ART semantic result: {data!r}')
PY
    done
    printf 'Eight Java semantic fixtures passed in interpreter and JIT-enabled ART: %s\n' "$record"
    ;;
  *) echo 'Usage: check-java-semantics.sh compile|host' >&2; exit 1 ;;
esac
