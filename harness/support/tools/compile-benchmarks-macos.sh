#!/usr/bin/env bash
# Compile once; use the identical DEX in both ART configurations.
set -euo pipefail
tools_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(dirname "$tools_dir")
art_arc_jdk=${ART_ARC_JDK:-<ANDROID_STUDIO>/Contents/jbr/Contents/Home}
art_arc_sdk=${ART_ARC_SDK:-$HOME<ANDROID_SDK>/sdk}
art_arc_build_tools=${ART_ARC_BUILD_TOOLS:-36.0.0}
out=${ART_ARC_BENCH_OUT:-$project_dir/results/benchmarks}
[[ -x $art_arc_jdk/bin/javac ]] || { echo 'Set ART_ARC_JDK to a JDK directory' >&2; exit 1; }
[[ -f $art_arc_sdk/build-tools/$art_arc_build_tools/lib/d8.jar ]] || { echo 'Set ART_ARC_SDK and ART_ARC_BUILD_TOOLS' >&2; exit 1; }
mkdir -p "$out/classes" "$out/dex"
"$art_arc_jdk/bin/javac" --release 11 -d "$out/classes" "$project_dir/benchmarks/java/ArcBench.java"
"$art_arc_jdk/bin/java" -cp "$art_arc_sdk/build-tools/$art_arc_build_tools/lib/d8.jar" \
  com.android.tools.r8.D8 --min-api 26 --output "$out/dex" \
  "$out/classes/ArcBench.class" "$out/classes/ArcBench\$Node.class" \
  "$out/classes/ArcBench\$VolatileSlots.class"
shasum -a 256 "$project_dir/benchmarks/java/ArcBench.java" "$out/dex/classes.dex" > "$out/input-sha256.txt"
python3 - "$project_dir/benchmarks/java/ArcBench.java" "$out" <<'PY'
import hashlib, json, pathlib, sys
source, out = map(pathlib.Path, sys.argv[1:])
(out / 'inputs.json').write_text(json.dumps({
    'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
    'dex_sha256': hashlib.sha256((out / 'dex/classes.dex').read_bytes()).hexdigest(),
}, indent=2) + '\n')
PY
"$art_arc_jdk/bin/java" -version > "$out/jdk-version.txt" 2>&1
printf 'Built benchmark DEX: %s\n' "$out/dex/classes.dex"
