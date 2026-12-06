#!/bin/bash
set -eo pipefail
S=<AOSP_ROOT>
P=<WORKSPACE>/results/lxr-exploratory-20261120/ms-baseline
mkdir -p "$S/out/lxr-signal-ms-20261120"
docker run --rm --name lxr-signal-ms-build-attempt7 --hostname androidarc-build --tmpfs /tmp:rw,exec,size=2g --tmpfs /src/out:rw,mode=1777 -e GOCACHE=/record/go-cache -e GOMAXPROCS=4 --workdir /src --mount "type=bind,src=$S,dst=/src,readonly" --mount "type=bind,src=$S/out/lxr-phase2-stock-20261117/art,dst=/src/art,readonly" --mount "type=bind,src=$S/out/lxr-signal-ms-20261120,dst=/src/out/lxr-signal-ms-20261120" --mount "type=bind,src=$P,dst=/record" sha256:2ff005964157cdcd391c3103fc57ac6fa5e87ec05d42f4fe4d0dfff36f468aa7 bash /record/build.sh > "$P/build-attempt7.log" 2>&1
