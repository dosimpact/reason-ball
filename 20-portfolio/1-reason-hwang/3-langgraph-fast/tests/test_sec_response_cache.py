import multiprocessing
import time
from pathlib import Path
from queue import Empty

import pytest

from domains.sec_modeling.response_cache import cached_response


def _read_from_worker(directory, key, start, barrier, invocations, results):
    assert start.wait(timeout=15)

    def fetch():
        invocations.put(key)
        if barrier is None:
            # Keep the miss open long enough for the other process to contend.
            time.sleep(0.15)
        else:
            barrier.wait(timeout=15)
        return "response for " + key

    results.put(cached_response(Path(directory) / key, fetch))


@pytest.mark.parametrize("same_key", [True, False])
def test_workers_share_only_the_requested_cache_key(tmp_path, same_key):
    context = multiprocessing.get_context("spawn")
    start = context.Event()
    barrier = None if same_key else context.Barrier(2)
    keys = ["first", "first" if same_key else "second"]
    expected_fetches = sorted(set(keys))
    invocations = context.Queue()
    results = context.Queue()
    try:
        workers = [
            context.Process(
                target=_read_from_worker,
                args=(str(tmp_path), key, start, barrier, invocations, results),
            )
            for key in keys
        ]
        try:
            for worker in workers:
                worker.start()
            start.set()
            for worker in workers:
                worker.join(timeout=20)
                assert worker.exitcode == 0
            assert sorted(results.get(timeout=3) for _ in keys) == sorted(
                "response for " + key for key in keys
            )
            assert sorted(invocations.get(timeout=3) for _ in expected_fetches) == expected_fetches
            with pytest.raises(Empty):
                invocations.get(timeout=0.2)
        finally:
            for worker in workers:
                if worker.is_alive():
                    worker.terminate()
                    worker.join(timeout=5)
    finally:
        invocations.close()
        results.close()


def test_failed_response_does_not_create_cache_value(tmp_path):
    target = tmp_path / "response.txt"

    def fail():
        raise ValueError("provider failed")

    with pytest.raises(ValueError, match="provider failed"):
        cached_response(target, fail)
    assert not target.exists()
    assert cached_response(target, lambda: "valid") == "valid"
    assert cached_response(target, fail) == "valid"
