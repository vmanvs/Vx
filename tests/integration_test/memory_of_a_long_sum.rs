//===- memory_of_a_long_sum.rs - Vx Compiler --------------------*- Rust -*-===//
//
// Part of the Vx Project, under the Apache License v2.0 with LLVM Exceptions.
// See LICENSE for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
// The type check of a sum of 1000 terms uses little memory. The checker copied the rest of the
// sum at each `+`, so this sum used 600 MB, and a sum of 2000 terms used 2.1 GB.
//===----------------------------------------------------------------------===//

use std::process::Command;

/// The most memory that vxc used until the end of the type check of `src`, in MiB.
fn peak_mib_of_type_check(src: &str) -> f64 {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("sum.vx");
    std::fs::write(&path, src).unwrap();
    // On Linux, the peak of a program includes the peak of the process that started it. This test
    // process can be large, so a small shell starts vxc. `exit` keeps the shell as its parent.
    let out = Command::new("sh")
        .args(["-c", "\"$0\" \"$@\"; exit $?"])
        .arg(env!("CARGO_BIN_EXE_vxc"))
        .args(["-j", "1", "--emit-mlir"])
        .arg(&path)
        .env("VX_PIPELINE_PHASES", "1")
        .output()
        .expect("failed to run vxc");
    let errors = String::from_utf8_lossy(&out.stderr);
    assert!(out.status.success(), "vxc failed:\n{errors}");
    // The line is `phase,type_check,<milliseconds>,<MiB>`.
    errors
        .lines()
        .find_map(|line| line.strip_prefix("phase,type_check,"))
        .and_then(|numbers| numbers.split(',').nth(1))
        .unwrap_or_else(|| panic!("no memory of the type check in:\n{errors}"))
        .parse()
        .unwrap()
}

#[test]
fn a_sum_of_1000_terms_type_checks_in_little_memory() {
    let sum = vec!["1"; 1000].join(" + ");
    let peak = peak_mib_of_type_check(&format!(
        "fn main() -> i32 {{\n  let _x : i64 = {sum};\n  return 0;\n}}\n"
    ));
    assert!(peak < 300.0, "the type check used {peak} MiB");
}
