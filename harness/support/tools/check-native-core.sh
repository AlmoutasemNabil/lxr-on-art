#!/usr/bin/env bash
# Portable algorithm validation; does not claim ART runtime compatibility.
set -euo pipefail
tool_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(dirname "$tool_dir")
art_arc_mode=${1:-Release}
case "$art_arc_mode" in Release|Sanitized) ;; *) echo 'Usage: check-native-core.sh [Release|Sanitized]' >&2; exit 1 ;; esac
art_arc_sanitize=OFF
art_arc_build_type=Release
if [[ $art_arc_mode == Sanitized ]]; then art_arc_sanitize=ON; art_arc_build_type=Debug; fi
core="$project_dir/experimental/deferred-rc"
cmake -S "$core" -B "$project_dir/build/core-$art_arc_mode" \
  -DCMAKE_BUILD_TYPE="$art_arc_build_type" -DDRC_SANITIZERS="$art_arc_sanitize"
cmake --build "$project_dir/build/core-$art_arc_mode" --parallel 4
ctest --test-dir "$project_dir/build/core-$art_arc_mode" --output-on-failure
analyzer="$project_dir/upstream/art/tools/rc-experiment"
if [[ -f $analyzer/CMakeLists.txt ]]; then
  cmake -S "$analyzer" -B "$project_dir/build/graph-$art_arc_mode" \
    -DCMAKE_BUILD_TYPE="$art_arc_build_type" -DRC_ENABLE_SANITIZERS="$art_arc_sanitize"
  cmake --build "$project_dir/build/graph-$art_arc_mode" --parallel 4
  ctest --test-dir "$project_dir/build/graph-$art_arc_mode" --output-on-failure
else
  printf 'Graph tests skipped: apply the ART research patch in upstream/art first.\n'
fi
