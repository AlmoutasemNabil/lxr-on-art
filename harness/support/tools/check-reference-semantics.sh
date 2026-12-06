#!/usr/bin/env bash
# Collection observations, not timing or exhaustive Java conformance tests.
set -euo pipefail
tools_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(dirname "$tools_dir")
out="$project_dir/results/reference-semantics"
[[ $# == 1 ]] || { echo 'Usage: check-reference-semantics.sh compile|host' >&2; exit 1; }
case "$1" in
  compile)
    art_arc_jdk=${ART_ARC_JDK:-<ANDROID_STUDIO>/Contents/jbr/Contents/Home}
    art_arc_sdk=${ART_ARC_SDK:-$HOME<ANDROID_SDK>/sdk}
    art_arc_build_tools=${ART_ARC_BUILD_TOOLS:-36.0.0}
    mkdir -p "$out/classes" "$out/dex"
    "$art_arc_jdk/bin/javac" --release 11 -d "$out/classes" \
      "$project_dir/benchmarks/java/ReferenceSemantics.java"
    "$art_arc_jdk/bin/java" -cp "$art_arc_sdk/build-tools/$art_arc_build_tools/lib/d8.jar" \
      com.android.tools.r8.D8 --min-api 26 --output "$out/dex" "$out/classes/"*.class
    shasum -a 256 "$project_dir/benchmarks/java/ReferenceSemantics.java" "$out/dex/classes.dex" \
      > "$out/input-sha256.txt"
    python3 - "$project_dir/benchmarks/java/ReferenceSemantics.java" "$out" <<'PY'
import hashlib, json, pathlib, sys
source, out = map(pathlib.Path, sys.argv[1:])
(out / 'inputs.json').write_text(json.dumps({
    'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
    'dex_sha256': hashlib.sha256((out / 'dex/classes.dex').read_bytes()).hexdigest(),
}, indent=2) + '\n')
PY
    "$art_arc_jdk/bin/java" -version > "$out/jdk-version.txt" 2>&1
    # Only a harness smoke test. The ART runner below is separate evidence.
    python3 - "$art_arc_jdk/bin/java" "$out" <<'PY'
import pathlib, subprocess, sys
out = pathlib.Path(sys.argv[2])
result = subprocess.run([sys.argv[1], '-Xms64m', '-Xmx64m', '-cp', str(out / 'classes'),
                         'ReferenceSemantics'], capture_output=True, text=True, timeout=180)
(out / 'hotspot-harness-smoke.json').write_text(result.stdout)
(out / 'hotspot-harness-smoke.stderr').write_text(result.stderr)
if result.returncode:
    raise SystemExit(f'HotSpot harness smoke failed ({result.returncode}); inspect {out}')
PY
    printf 'Reference fixtures compiled; HotSpot harness smoke passed. ART still required.\n'
    ;;
  host)
    source "$tools_dir/art-common.sh"
    art_arc_check
    art_arc_set_output
    launcher="$OUT_DIR/host/linux-x86/bin/art"
    [[ -x $launcher && -s $out/dex/classes.dex ]] || \
      art_arc_die 'Build ART and compile the reference-semantics DEX first.'
    python3 - "$project_dir/benchmarks/java/ReferenceSemantics.java" "$out" <<'PY'
import hashlib, json, pathlib, sys
source, out = map(pathlib.Path, sys.argv[1:])
record = json.loads((out / 'inputs.json').read_text())
if record != {
    'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
    'dex_sha256': hashlib.sha256((out / 'dex/classes.dex').read_bytes()).hexdigest(),
}:
    raise SystemExit('Reference fixture inputs changed; compile them again before running')
PY
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    record="$project_dir/results/$ART_ARC_LABEL-reference-semantics-$stamp-$$"
    mkdir -p "$record"
    boot_flag_text=$(python3 "$tools_dir/host_art_boot.py" flags --host-out "$OUT_DIR/host/linux-x86" --bits 64 --record "$record/boot-configuration.json")
    mapfile -t boot_flags <<< "$boot_flag_text"
    export ANDROID_LOG_TAGS='*:w'  # Keep image-fallback errors visible.
    cp "$project_dir/benchmarks/java/ReferenceSemantics.java" "$record/ReferenceSemantics.java"
    cp "$out/dex/classes.dex" "$record/classes.dex"
    sha256sum "$record/ReferenceSemantics.java" "$record/classes.dex" "$launcher" \
      "$OUT_DIR/host/linux-x86/bin/dalvikvm64" \
      "$OUT_DIR/host/linux-x86/lib64/libart.so" "$OUT_DIR/host/linux-x86/lib64/libartd.so" \
      > "$record/input-runtime-sha256.txt"
    printf '%s\n' "$OUT_DIR" > "$record/output-directory.txt"
    for variant in release debug; do
      for mode in interpreter jit; do
        flags=(--64 --no-compile)
        if [[ $variant == debug ]]; then flags+=(--debug); fi
        if [[ $mode == interpreter ]]; then flags+=(-Xint); else flags+=(-Xusejit:true); fi
        timeout --foreground -k 10s 180s bash "$launcher" "${flags[@]}" \
          "${boot_flags[@]}" -Xms64m -Xmx64m -cp "$record/classes.dex" ReferenceSemantics \
          > "$record/$variant-$mode.json" 2> "$record/$variant-$mode.stderr"
        python3 "$tools_dir/host_art_boot.py" check-stderr "$record/$variant-$mode.stderr"
        python3 - "$record/$variant-$mode.json" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    data = json.load(stream)
expected = {'schema': 1, 'suite': 'arc-reference-semantics', 'passed': 6,
            'finalizations': 1, 'vm': 'Dalvik'}
if data != expected:
    raise SystemExit(f'Unexpected reference-semantics result: {data!r}')
PY
      done
    done
    printf '%s\n' "$record" > "$project_dir/results/latest-$ART_ARC_LABEL-reference-semantics-path.txt"
    printf 'Six reference/monitor checks passed in four ART configurations: %s\n' "$record"
    ;;
  *) echo 'Usage: check-reference-semantics.sh compile|host' >&2; exit 2 ;;
esac
