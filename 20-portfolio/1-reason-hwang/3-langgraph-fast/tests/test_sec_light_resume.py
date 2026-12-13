import fcntl
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from domains.sec_modeling.classification import MalformedStructuredPayload
from scripts import sec_light_resume as resume


def test_skip_requires_both_active_generations_and_matching_readback(tmp_path):
    source = {
        "cik": "1",
        "accessionNo": "a",
        "sourceHash": "hash",
        "inputGenerationId": "base",
    }
    heads = {"2": "m2", "3": "m3"}
    report = tmp_path / "a.json"
    report.write_text(json.dumps(dict(source, lightGenerations=heads)))
    assert resume.verified_report(source, heads, [tmp_path])
    assert not resume.verified_report(source, {"2": "m2"}, [tmp_path])
    assert not resume.verified_report(source, {**heads, "3": "new"}, [tmp_path])
    assert not resume.verified_report(
        {**source, "inputGenerationId": "new"}, heads, [tmp_path]
    )


def test_unpinned_manifest_fails_before_query(tmp_path):
    (tmp_path / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        resume.load_cohort(tmp_path)


@pytest.mark.parametrize("reconciled", [False, True])
def test_preview_run_then_execute_and_reconcile(monkeypatch, tmp_path, reconciled):
    args = ["resume", "--data-dir", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", args)
    cohort = [{"accessionNo": "a"}]
    monkeypatch.setattr(resume, "load_cohort", lambda directory: cohort)
    pending = list(cohort)
    monkeypatch.setattr(resume, "pending_filings", lambda rows, dirs: list(pending))
    assert resume.main() == 0
    assert list(tmp_path.iterdir()) == []

    calls = []

    def process(rows, bff, output, workers):
        calls.append((bff, workers, resume.os.environ["SEC_CLASSIFICATION_PROVIDER"]))
        if reconciled:
            pending.clear()
        return True

    monkeypatch.setattr(resume, "process_pending", process)
    for key in (
        "SEC_CLASSIFICATION_PROVIDER",
        "SEC_CLASSIFICATION_MODEL",
        "SEC_BENCHMARK_USAGE_DIR",
        "SEC_EXTRACTION_BASE_URL",
    ):
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key, raising=False)
    args.append("--execute")
    assert resume.main() == int(not reconciled)
    assert calls == [("http://127.0.0.1:2980", 3, "oauth-responses")]


def test_active_lock_blocks_second_executor_before_query(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sys, "argv", ["resume", "--data-dir", str(tmp_path), "--execute"]
    )
    monkeypatch.setattr(resume, "load_cohort", lambda directory: [])
    (tmp_path / "light-full").mkdir()
    with (tmp_path / "light-full/run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            resume.main()


def test_retry_only_transient_errors(monkeypatch):
    attempts = iter(
        [ValueError("SEC OAuth classifier failed with HTTP 502"), "verified"]
    )

    def publish(*args):
        result = next(attempts)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(resume, "process_filing", publish)
    delays = []
    monkeypatch.setattr(resume.time, "sleep", delays.append)
    assert resume.process_with_retry({"accessionNo": "a"}, "", None) == "verified"
    assert delays == [15]
    attempts = iter([ValueError("source changed")])
    with pytest.raises(ValueError, match="source changed"):
        resume.process_with_retry({"accessionNo": "a"}, "", None)
    assert delays == [15]
    attempts = iter([ValueError("SEC OAuth classifier failed with HTTP 502")] * 3)
    delays.clear()
    with pytest.raises(ValueError, match="502"):
        resume.process_with_retry({"accessionNo": "a"}, "", None)
    assert delays == [15, 60]


@pytest.mark.parametrize("malformed", [True, False])
def test_only_malformed_filing_failure_leaves_the_queue_running(
    monkeypatch, capsys, malformed
):
    def executor(*, max_workers, mp_context):
        return ThreadPoolExecutor(max_workers=max_workers)

    handled = []

    def process(row, bff, output):
        accession = row["accessionNo"]
        handled.append(accession)
        if accession == "affected":
            if malformed:
                raise MalformedStructuredPayload("Incomplete response")
            raise ValueError("source changed")
        return {"elapsedSeconds": 1}

    monkeypatch.setattr(resume, "ProcessPoolExecutor", executor)
    monkeypatch.setattr(resume, "process_with_retry", process)
    filings = [{"accessionNo": accession} for accession in ("affected", "next")]

    assert not resume.process_pending(filings, "", None, 1)
    messages = capsys.readouterr().out
    if malformed:
        assert handled == ["affected", "next"]
        assert "affected DEFERRED Incomplete response" in messages
        assert "next verified" in messages
    else:
        assert handled == ["affected"]
        assert "affected FAILED source changed" in messages
