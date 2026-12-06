#!/bin/bash
set -eo pipefail
S=<AOSP_ROOT>
P=<WORKSPACE>/results/lxr-exploratory-20261120/ms-baseline
E=<WORKSPACE>/results/baseline-preserved-20261111T014912Z-46114
docker run --rm --name lxr-ms-readiness --tmpfs /tmp:rw,exec,size=512m --workdir /src --mount "type=bind,src=$S,dst=/src,readonly" --mount "type=bind,src=$S/out/lxr-phase2-stock-20261117/art,dst=/src/art,readonly" --mount "type=bind,src=$P,dst=/record" --mount "type=bind,src=$E,dst=/evidence,readonly" sha256:2ff005964157cdcd391c3103fc57ac6fa5e87ec05d42f4fe4d0dfff36f468aa7 python3 /record/run-readiness-probes.py > "$P/readiness-workflow.stdout" 2> "$P/readiness-workflow.stderr"
