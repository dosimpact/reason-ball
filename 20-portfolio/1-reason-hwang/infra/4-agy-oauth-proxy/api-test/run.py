"""Run Bruno against an isolated local server and disposable Antigravity CLI."""

import os
import re
import select
import shutil
import subprocess
import tempfile
from pathlib import Path

COLLECTION = Path(__file__).resolve().parent
FIXTURE = """#!/usr/bin/env python3
import json
import sys

args = sys.argv[1:]
if args == ["--version"]:
    print("test-cli")
    sys.exit(0)

assert "--output-format" in args and args[args.index("--output-format") + 1] == "json"
assert any("Checklist: build, test." in arg for arg in args)
print(json.dumps({"status": "SUCCESS", "response": "pong"}))
"""


def main():
    bru = shutil.which("bru")
    if not bru:
        raise SystemExit("Install @usebruno/cli or make bru available on PATH.")

    with tempfile.TemporaryDirectory(prefix="agy-api-test-") as directory:
        cli = Path(directory) / "agy"
        cli.write_text(FIXTURE)
        cli.chmod(0o700)
        environment = {
            "PATH": directory + os.pathsep + os.environ["PATH"],
            "HOME": directory,
            "AGY_PROXY_PORT": "0",
        }
        with subprocess.Popen(
            ["node", "server.mts"],
            cwd=COLLECTION.parent,
            env=environment,
            stdout=subprocess.PIPE,
            text=True,
        ) as server:
            try:
                if not select.select([server.stdout], [], [], 10)[0]:
                    raise RuntimeError("Timed out waiting for the server to start")
                startup = server.stdout.readline()
                address = re.search(r"http://127\.0\.0\.1:\d+", startup)
                if not address:
                    raise RuntimeError(f"Missing server address in startup log: {startup!r}")
                subprocess.run(
                    [bru, "run", "--env-var", f"baseUrl={address.group()}"],
                    cwd=COLLECTION,
                    check=True,
                    timeout=60,
                )
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


if __name__ == "__main__":
    main()
