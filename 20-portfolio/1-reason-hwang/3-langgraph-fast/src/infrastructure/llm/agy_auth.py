"""Shared AGY sign-in check. Only the explicit --ensure command may log in."""

import argparse
import asyncio
import os
import subprocess
import sys
from contextlib import suppress
from tempfile import TemporaryDirectory


class LoginRequired(RuntimeError):
    def __init__(self):
        super().__init__("AGY login required. Run 'agy login' as the server user.")


def agy_environment() -> dict[str, str]:
    # Use the CLI's local sign-in, never application API keys.
    return {
        key: os.environ[key]
        for key in ("HOME", "PATH", "TMPDIR", "LANG", "LC_ALL", "USER")
        if key in os.environ
    }


async def require_login(cwd: str, env: dict[str, str], timeout: float = 10) -> None:
    """Check without a terminal, browser, prompt, or account details in logs."""
    try:
        process = await asyncio.create_subprocess_exec(
            "agy",
            "login",
            "--status",
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError as error:
        raise RuntimeError("AGY CLI not found. Install agy and check PATH.") from error
    except OSError as error:
        raise RuntimeError("Could not start the AGY login check.") from error
    try:
        code = await asyncio.wait_for(process.wait(), timeout)
    except TimeoutError as error:
        raise RuntimeError("AGY login check timed out.") from error
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if code == 1:
        raise LoginRequired()
    if code != 0:
        raise RuntimeError(f"AGY login check failed (exit {code}).")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ensure", action="store_true", help="Sign in if needed and verify again."
    )
    args = parser.parse_args()
    env = agy_environment()
    try:
        with TemporaryDirectory(prefix="agy-login-") as cwd:
            try:
                asyncio.run(require_login(cwd, env))
            except LoginRequired:
                if not args.ensure:
                    raise
                print("AGY login required. Starting 'agy login'...", flush=True)
                if subprocess.call(["agy", "login"], cwd=cwd, env=env) != 0:
                    raise RuntimeError("AGY login failed or was cancelled.") from None
                asyncio.run(require_login(cwd, env))
    except LoginRequired as error:
        print(error, file=sys.stderr)
        return 1
    except (RuntimeError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    print("AGY CLI is signed in.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
