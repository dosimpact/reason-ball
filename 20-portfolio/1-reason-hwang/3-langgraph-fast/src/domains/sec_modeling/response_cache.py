"""Single-flight filesystem cache for SEC extraction and topic responses."""

import fcntl
import tempfile
from collections.abc import Callable
from pathlib import Path


def cached_response(path: Path, fetch: Callable[[], str]) -> str:
    """Share a response across modeling processes that use the same local cache."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        pass

    path.parent.mkdir(parents=True, exist_ok=True)
    # Keep the lock inode so a waiting process and a new caller always acquire
    # the same lock. A process exit releases flock without additional state.
    with path.with_suffix(path.suffix + ".lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            pass

        response = fetch()
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
        try:
            temporary.write_text(response, encoding="utf-8")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        return response
