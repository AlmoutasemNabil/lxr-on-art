#!/usr/bin/env bash
# Run inside Linux with this directory mounted read/write; never initializes ART/MMTk.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
[[ $(uname -s) == Linux ]] || { echo "Requires the isolated Linux toolchain" >&2; exit 2; }
[[ ! -e "$root/PAUSE-COMPILATION" ]] || { echo "Compilation paused for baseline measurements" >&2; exit 3; }
[[ $(git -C "$root/upstream/mmtk-art" rev-parse HEAD) == 1e5c0e0804222d59bf43e41235a2d0c5edc1d312 ]]
[[ $(git -C "$root/upstream/mmtk-core" rev-parse HEAD) == d154f4f0dcca27439b920165ce5c948ca18aef24 ]]
export PATH="$root/toolchain/rust-1.92.0/bin:$PATH"
export CARGO_HOME="$root/cargo-home" CARGO_TARGET_DIR="$root/target" CARGO_BUILD_JOBS=1
ulimit -c 0
cd "$root"
case "${1:-contract}" in
 contract) exec /usr/bin/time -v cargo test --locked --offline -p art-lxr-contract-check ;;
 contract-check) exec /usr/bin/time -v cargo check --locked --offline -p art-lxr-contract-check ;;
 atrace) exec /usr/bin/time -v cargo check --locked --offline -p aosp-atrace-source ;;
 full) exec /usr/bin/time -v cargo check --locked --offline -p art-lxr-full-binding-check ;;
 full-ordinary) exec /usr/bin/time -v cargo check --locked --offline -p art-lxr-full-binding-check --no-default-features ;;
 *) echo "Usage: $0 {contract|contract-check|atrace|full|full-ordinary}" >&2; exit 2 ;;
esac
