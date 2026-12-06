use std::{env, path::PathBuf};
fn main() {
    let host = env::var("HOST").unwrap();
    let target = env::var("TARGET").unwrap();
    assert_eq!(
        host, "x86_64-unknown-linux-gnu",
        "research bridge is pinned to Linux x86_64"
    );
    assert_eq!(
        host, target,
        "cross compilation is not validated by this bridge"
    );
    let clang_root = PathBuf::from(
        env::var_os("AOSP_CLANG_ROOT")
            .unwrap_or_else(|| "/src/prebuilts/clang/host/linux-x86/clang-r547379".into()),
    );
    assert!(
        clang_root.join("lib/libclang.so").is_file(),
        "Pinned AOSP libclang is required"
    );
    env::set_var("LIBCLANG_PATH", clang_root.join("lib"));
    for name in [
        "vendor/bindgen/cutils_trace.h",
        "vendor/bindgen/cutils_trace_wrap.h",
        "vendor/bindgen/cutils_trace_wrap.c",
        "vendor/include/cutils/trace.h",
        "vendor/include/cutils/compiler.h",
    ] {
        println!("cargo:rerun-if-changed={name}");
    }
    println!("cargo:rerun-if-env-changed=AOSP_CLANG_ROOT");
    println!("cargo:rerun-if-env-changed=AOSP_CUTILS_LIB_DIR");
    // libclang does not inherit the driver's resource-directory discovery. Use
    // the builtin headers from the same pinned Clang, including stdatomic.h.
    let resources = clang_root.join("lib/clang/20");
    assert!(resources.join("include/stdatomic.h").is_file());
    let bindings = bindgen::Builder::default()
        .header("vendor/bindgen/cutils_trace.h")
        .clang_arg(format!("-resource-dir={}", resources.display()))
        .clang_args([
            "-x",
            "c",
            "-std=c11",
            "--target=x86_64-linux-gnu",
            "-Ivendor/include",
        ])
        .allowlist_function("atrace_.*")
        .allowlist_var("ATRACE_.*")
        .allowlist_var("atrace_.*")
        .generate()
        .expect("Generate real AOSP tracing bindings");
    bindings
        .write_to_file(PathBuf::from(env::var("OUT_DIR").unwrap()).join("cutils_trace.rs"))
        .expect("Write generated tracing bindings");
    cc::Build::new()
        .compiler(clang_root.join("bin/clang"))
        .include("vendor/include")
        .include("vendor/bindgen")
        .file("vendor/bindgen/cutils_trace_wrap.c")
        .flag("-std=c11")
        .compile("cutils_trace_bindgen_wrap");
    if let Some(path) = env::var_os("AOSP_CUTILS_LIB_DIR") {
        println!(
            "cargo:rustc-link-search=native={}",
            PathBuf::from(path).display()
        );
    }
    // Deliberately retain the real runtime dependency. cargo check does not prove
    // that libcutils can be linked, initialized or used on Android.
    println!("cargo:rustc-link-lib=dylib=cutils");
}
