"""Download the compared generators at the versions listed in ``rivals.json``.

    python benchmark/fetch_rivals.py

Needs git and npm. clack is written in Rust and is skipped without cargo; set ``CARGO``
if it is not on the path. Nothing downloaded is run outside a sandbox: npm's install
scripts are off, esbuild only reads the TypeScript, and cargo compiles without network.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from work import HERE, RIVALS

# esbuild, and what the TypeScript generators import at run time.
NPM_PACKAGES = (
    "esbuild@0.28.2",
    "debug@4.4.3",
    "mersenne-twister@1.1.0",
    "tslib@2.8.1",
    "zod@3.25.76",
    "@ulixee/commons@2.0.0-alpha.34",
    "@ulixee/unblocked-specification@2.0.0-alpha.34",
)
TYPESCRIPT_ENTRIES = {
    "typerr": "src/index.ts",
    "puppeteer-humanize": "src/index.ts",
    "definitely-not-a-robot": "src/index.ts",
    "humanjs": "packages/core/src/index.ts",
    "hero": "plugins/default-human-emulator/index.ts",
}

# clack's command line program types in real time. This one uses its engine directly:
# it reads "wpm seed text" lines and answers with "milliseconds,byte" pairs.
CLACK_DRIVER = """\
use clack_core::{ClackConfig, ClackEngine};
use std::io::{BufRead, Write};

fn main() {
    let mut out = std::io::stdout();
    for line in std::io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut fields = line.splitn(3, ' ');
        let mut config = ClackConfig::default();
        config.wpm = fields.next().unwrap().parse().unwrap();
        config.seed = Some(fields.next().unwrap().parse().unwrap());
        config.no_errors = true;
        let mut engine = ClackEngine::new(config).unwrap();
        engine.feed(fields.next().unwrap().as_bytes());
        engine.finish();
        let mut answer = Vec::new();
        while let Some(event) = engine.next_event() {
            for (index, byte) in event.bytes.iter().enumerate() {
                let delay = if index == 0 { event.delay_ms } else { 0 };
                answer.push(format!("{},{}", delay, byte));
            }
        }
        writeln!(out, "{}", answer.join(" ")).unwrap();
        out.flush().unwrap();
    }
}
"""


def checkout(folder: Path, url: str, commit: str) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(folder), *args], check=True)

    folder.mkdir(parents=True, exist_ok=True)
    git("init", "--quiet")
    git("fetch", "--quiet", "--depth=1", url, commit)
    git("checkout", "--quiet", "FETCH_HEAD")


def fetch(name: str, rival: dict) -> None:
    checkout(RIVALS / name, rival["url"], rival["commit"])
    print(name, flush=True)


def bundle_typescript() -> None:
    """Turn every TypeScript generator into one file that node can load."""
    npm = RIVALS / "npm"
    npm.mkdir(exist_ok=True)
    options = ("--ignore-scripts", "--no-audit", "--no-fund", "--save-exact")
    subprocess.run(
        ["npm", "install", "--silent", "--prefix", npm, *options, *NPM_PACKAGES],
        check=True,
    )
    for name, entry in TYPESCRIPT_ENTRIES.items():
        subprocess.run(
            [
                npm / "node_modules/.bin/esbuild",
                RIVALS / name / entry,
                "--bundle",
                "--platform=node",
                "--format=cjs",
                "--log-level=error",
                # The repositories' own settings extend packages that are not installed.
                '--tsconfig-raw={"compilerOptions": {"experimentalDecorators": true}}',
                f"--outfile={npm / name}.cjs",
            ],
            env={**os.environ, "NODE_PATH": str(npm / "node_modules")},
            check=True,
        )
        print(f"{name} bundled", flush=True)


def build_clack() -> None:
    cargo = os.environ.get("CARGO") or shutil.which("cargo")
    if cargo is None:
        print("clack skipped: it needs cargo to be compiled")
        return
    # Past rustup's shims, to the folder that has everything the sandbox needs.
    rustc = Path(cargo).with_name("rustc")
    sysroot = subprocess.check_output([rustc, "--print", "sysroot"], text=True)
    toolchain = Path(sysroot.strip())
    cargo = toolchain / "bin/cargo"
    path = f"{toolchain / 'bin'}:/usr/bin"
    clack = RIVALS / "clack"
    crates = RIVALS / "cargo"
    crates.mkdir(exist_ok=True)
    driver = clack / "clack-core/examples/benchmark.rs"
    driver.parent.mkdir(exist_ok=True)
    driver.write_text(CLACK_DRIVER)
    subprocess.run(
        [
            cargo,
            "fetch",
            "--quiet",
            "--locked",
            "--manifest-path",
            clack / "Cargo.toml",
        ],
        env={**os.environ, "CARGO_HOME": str(crates), "PATH": path},
        check=True,
    )
    # Build scripts are code from the internet too.
    subprocess.run(
        ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv"]
        + ["--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib"]
        + ["--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin"]
        + ["--ro-bind", "/etc", "/etc", "--proc", "/proc", "--dev", "/dev"]
        + ["--tmpfs", "/tmp", "--tmpfs", "/home"]
        + ["--ro-bind", toolchain, toolchain]
        + ["--bind", clack, clack, "--bind", crates, crates, "--chdir", clack]
        + ["--setenv", "PATH", path]
        + ["--setenv", "HOME", "/tmp", "--setenv", "CARGO_HOME", crates]
        + [cargo, "build", "--quiet", "--release", "--offline", "--locked"]
        + ["--jobs", "4", "--package", "clack-core", "--example", "benchmark"],
        check=True,
    )
    print("clack compiled")


def main() -> None:
    rivals = json.loads((HERE / "rivals.json").read_text())
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, rivals, rivals.values()))
    bundle_typescript()
    build_clack()


if __name__ == "__main__":
    main()
