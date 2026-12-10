"""Single-flight filesystem cache for SEC extraction and topic responses."""

import fcntl
import tempfile
from collections.abc import Callable
from pathlib import Path


def cached_response(
    path: Path, fetch: Callable[[], str], *, valid: Callable[[str], bool] | None = None
) -> str:
    """Share a response across modeling processes that use the same local cache."""
    def read_cache() -> str | None:
        try:
            content = path.read_text(encoding="utf-8")
        except (FileNotFoundError, UnicodeDecodeError):
            return None
        return content if valid is None or valid(content) else None

    cached = read_cache()
    if cached is not None:
        return cached

    path.parent.mkdir(parents=True, exist_ok=True)
    # Keep the lock inode so a waiting process and a new caller always acquire
    # the same lock. A process exit releases flock without additional state.
    with path.with_suffix(path.suffix + ".lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cached = read_cache()
        if cached is not None:
            return cached

        response = fetch()
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
        try:
            temporary.write_text(response, encoding="utf-8")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        return response
