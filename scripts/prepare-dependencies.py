"""Verify the pinned FuelGuard codec dependency for MoonBit 1.0 RC."""

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryFile


ROOT = Path(__file__).resolve().parents[1]
CODEC_CACHE_SHA256 = "1496dfb602d9ab6bff8c84b028397cf627e544548bef5a3e2935fccd4ec152ed"
CODEC_MODULE = "Atman-Angle/fuelguard-codec"
WORKSPACES = {".": "wasm", "cmd/run": "native", "bench/native": "native",
              "integration/generated/worker": "native"}


def check_hash(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"unexpected SHA-256: {path}")


def prepare(workspace):
    project = ROOT / workspace
    target = WORKSPACES[workspace]
    with TemporaryFile(mode="w+") as log:
        result = subprocess.run(["moon", "check", "--dry-run", "--no-mbti", "--target", target],
                                cwd=project, stdout=log)
        if result.returncode:
            log.seek(0)
            print(log.read(), end="")
            result.check_returncode()
    home = Path(os.environ.get("MOON_HOME") or Path.home() / ".moon")
    cache = home / "registry/cache/Atman-Angle/fuelguard-codec/0.1.1.zip"
    if CODEC_CACHE_SHA256 != "pending":
        check_hash(cache, CODEC_CACHE_SHA256)
    package = project / ".mooncakes/Atman-Angle/fuelguard-codec"
    if not package.exists():
        raise FileNotFoundError(
            f"{CODEC_MODULE}@0.1.1 is not installed at {package}; run moon update first"
        )
    print(f"Prepared {workspace} for {target}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", nargs="*", metavar="WORKSPACE",
                        help="defaults to the root module; choices: " + ", ".join(WORKSPACES))
    args = parser.parse_args()
    for workspace in args.workspace or ["."]:
        if workspace not in WORKSPACES:
            parser.error(f"unknown workspace: {workspace}")
        prepare(workspace)


if __name__ == "__main__":
    main()
