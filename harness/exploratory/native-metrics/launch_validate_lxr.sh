#!/bin/bash
set -eo pipefail
P=<WORKSPACE>/results/lxr-exploratory-20261120/native-metrics
S=<AOSP_ROOT>
docker run --rm --name lxr-signal-metrics-validate --network=none --workdir /src --mount "type=bind,src=$S,dst=/src,readonly" --mount "type=bind,src=$S/out/lxr-phase1-closeout-v2/art,dst=/src/art,readonly" --mount "type=bind,src=$S/out/lxr-phase1-closeout-v2/build,dst=/src/out/mmtk-headless-v2,readonly" --mount "type=bind,src=$P,dst=/metrics" sha256:2ff005964157cdcd391c3103fc57ac6fa5e87ec05d42f4fe4d0dfff36f468aa7 env LD_LIBRARY_PATH=/src/out/mmtk-headless-v2/host/linux-x86/lib64 python3 /metrics/validate_linkage.py lxr > "$P/lxr-linkage-validation.log" 2>&1
