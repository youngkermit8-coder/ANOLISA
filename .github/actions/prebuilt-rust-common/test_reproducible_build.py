#!/usr/bin/env python3
"""Exercise path remapping with the same Rust compiler used by the wrapper."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "reproducible_build", Path(__file__).with_name("reproducible-build.py")
)
assert SPEC and SPEC.loader
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)


class ReproducibleBuildTests(unittest.TestCase):
    def test_existing_flags_are_preserved(self) -> None:
        self.assertEqual(
            BUILD.rustflags_from_environment({"RUSTFLAGS": "-C opt-level=2"}),
            ["-C", "opt-level=2"],
        )
        self.assertEqual(
            BUILD.rustflags_from_environment({
                "RUSTFLAGS": "ignored",
                "CARGO_ENCODED_RUSTFLAGS": "-C\x1fopt-level=2",
            }),
            ["-C", "opt-level=2"],
        )

    @unittest.skipUnless(shutil.which("rustc"), "requires an installed Rust compiler")
    def test_registry_hash_does_not_change_embedded_filename(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_root = root / "project"
            source_root.mkdir()
            cargo_home = root / "cargo"
            sources = []
            for registry in ("index.crates.io-first", "index.crates.io-second"):
                source = cargo_home / "registry/src" / registry / "demo-1.0.0/main.rs"
                source.parent.mkdir(parents=True)
                source.write_text(
                    'fn main() { println!("{}", file!()); }', encoding="utf-8"
                )
                sources.append(source)
            env = BUILD.reproducible_environment(
                source_root, "1700000000", {**os.environ, "CARGO_HOME": str(cargo_home)}
            )
            flags = BUILD.rustflags_from_environment(env)
            outputs = []
            for index, source in enumerate(sources):
                binary = root / f"demo-{index}"
                subprocess.run(
                    ["rustc", *flags, str(source), "-o", str(binary)],
                    env=env, check=True, capture_output=True,
                )
                output = subprocess.check_output([str(binary)], text=True).strip()
                outputs.append(output)
            self.assertEqual(
                outputs, ["/cargo/registry/src/canonical/demo-1.0.0/main.rs"] * 2
            )

    def test_generic_cargo_and_source_mappings_remain_available(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(BUILD, "rust_sysroot", return_value=root / "toolchain"):
                env = BUILD.reproducible_environment(
                    root / "project", "123",
                    {"CARGO_HOME": str(root / "cargo"), "RUSTFLAGS": "-C opt-level=2"},
                )
            flags = BUILD.rustflags_from_environment(env)
            self.assertIn(f"--remap-path-prefix={root / 'cargo'}=/cargo", flags)
            self.assertIn(f"--remap-path-prefix={root / 'project'}=/workspace", flags)
            self.assertEqual(env["SOURCE_DATE_EPOCH"], "123")
            self.assertNotIn("RUSTFLAGS", env)


if __name__ == "__main__":
    unittest.main()
