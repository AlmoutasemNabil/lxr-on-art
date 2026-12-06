# Actual AOSP tracing source bridge

These Cargo manifests adapt the unmodified AOSP `atrace` Rust source for type
checking alongside this experiment. `INPUTS.json` pins repository commits, original
paths and byte-for-byte SHA-256 hashes. Source notices and Apache-2.0 licenses are
retained. This is a packaging adaptation, not a replacement tracing implementation.

The bindings are generated from the actual headers with pinned AOSP Clang
`clang-r547379` / libclang, using the allowlists in the original `Android.bp`.
The original `cutils_trace_wrap.c` is compiled with that Clang. The resulting Rust
crate declares both the wrapper archive and **real dynamic `libcutils` linkage**.
No no-op functions or fake tag constants are supplied by the bridge.

`cargo check` checks Rust types and compiles the C wrapper, but does not validate a
native link or tracing at runtime. A subsequent native link requires a compatible
`libcutils` (optionally located using `AOSP_CUTILS_LIB_DIR`), and must still respect
the research binding's disabled startup. Only native Linux x86_64 generation has
been validated; this is not an Android cross-build. The original Rust source's
mock-based inline tests are not enabled by these check-only Cargo manifests.

The default compiler location is the read-only AOSP mount
`/src/prebuilts/clang/host/linux-x86/clang-r547379`; set `AOSP_CLANG_ROOT` for another
mount of the same pinned compiler. Generated bindings and compiled wrapper archive
hashes are recorded in the experiment evidence, along with the exact compiler hash.
