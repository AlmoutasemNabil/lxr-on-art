#!/bin/bash
set -eo pipefail
cd /src
touch /src/out/.out-dir
export SOONG_ALLOW_MISSING_DEPENDENCIES=true
export ART_DEFAULT_GC_TYPE=MS ART_USE_READ_BARRIER=false
export OUT_DIR=/src/out/lxr-signal-ms-20261120
source build/envsetup.sh
banchan com.android.art x86_64
unset TARGET_BUILD_APPS
export TARGET_BUILD_UNBUNDLED=true
mapfile -t ms_targets < /record/build-targets.txt
m -j4 "${ms_targets[@]}"
