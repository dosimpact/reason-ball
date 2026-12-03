"""Bounded validation feedback and one repair pass for new canvas declarations."""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import os
import re
import stat
import time
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable
from contextvars import ContextVar
from itertools import islice
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from graph.subgraph.openui_output.catalog import load_openui_catalog
from graph.subgraph.openui_output.workflow import GeneratedUI

from ...diagnostics import log_failure
from ...schemas import BLOCK_LIMIT_MESSAGE, MAX_CANVAS_PROGRAM_LENGTH
from .program import reachable_statements, render, scoped_patch, tokens

_MAX_ERRORS = 12
_MAX_ERROR_LENGTH = 600
_MAX_CAPTURES = 128
_CAPTURE_PREFIX = "candidate-"
_QUERY = re.compile(r"=\s*Query\s*\(")
_PANEL = re.compile(r"\b(Card|QueryPanel|Disclosure|Tabs|Table|Chart|FinancialChartPlot)\s*\(")
_LENGTH_ERROR = re.compile(r"\b(?:length|characters|character|too big|길이|문자)\b.*256[_,]?000|256[_,]?000.*(?:characters|character|자)", re.IGNORECASE)


class CanvasProgramValidationError(ValueError):
    def __init__(
        self, code: str, *, retryable: bool = False, errors: Iterable[str] = (),
        candidateHash: str | None = None, charCount: int = 0,
    ) -> None:
        self.code = code
        self.retryable = retryable
        self.errors = [error[:_MAX_ERROR_LENGTH] for error in islice(errors, _MAX_ERRORS)]
        self.candidateHash = candidateHash
        self.charCount = charCount
        super().__init__(f"리서치 캔버스 OpenUI 검증에 실패했습니다. ({code})")

    def model_payload(self) -> dict:
        return {
            "parserErrors": self.errors,
            "candidateHash": self.candidateHash,
            "charCount": self.charCount,
        }


def _capture_candidate(program: str, error: CanvasProgramValidationError) -> None:
    directory = os.getenv("RESEARCH_CANVAS_DIAGNOSTICS_DIR")
    if not directory:
        return
    try:
        path = Path(directory)
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.getuid():
                return
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with os.scandir(fd) as entries:
                captures = (entry for entry in entries if entry.name.startswith(_CAPTURE_PREFIX))
                if sum(1 for _ in islice(captures, _MAX_CAPTURES)) >= _MAX_CAPTURES:
                    return
            name = f"{_CAPTURE_PREFIX}{uuid.uuid4().hex}.json"
            raw = program.encode("utf-8", errors="replace")
            source = raw[:MAX_CANVAS_PROGRAM_LENGTH].decode("utf-8", errors="ignore")
            capture_fd = os.open(
                name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd,
            )
            try:
                with os.fdopen(capture_fd, "w", encoding="utf-8") as file:
                    json.dump({
                        "code": error.code,
                        **error.model_payload(),
                        "program": source,
                        "truncated": len(raw) > MAX_CANVAS_PROGRAM_LENGTH,
                    }, file, ensure_ascii=True)
            except OSError:
                os.unlink(name, dir_fd=fd)
                raise
        finally:
            os.close(fd)
    except (OSError, ValueError):
        # Diagnostics are best effort and never affect editing.
        return


def validation_failure(
    program: str, errors: Iterable[str], *, code: str | None = None,
) -> CanvasProgramValidationError:
    details = list(errors)
    # Host counts JavaScript UTF-16 code units, including pairs such as emoji.
    chars = len(program.encode("utf-16-le", errors="surrogatepass")) // 2
    if chars > MAX_CANVAS_PROGRAM_LENGTH or any(_LENGTH_ERROR.search(detail) for detail in details):
        code = "program_length_limit"
    elif BLOCK_LIMIT_MESSAGE in details:
        code = "block_limit"
    error = CanvasProgramValidationError(
        code or "program_invalid", retryable=code is None, errors=details,
        candidateHash=hashlib.sha256(program.encode("utf-8", errors="surrogatepass")).hexdigest(),
        charCount=chars,
    )
    log_failure("openui_validation_failed", error_count=len(details),
                candidate_hash=error.candidateHash, char_count=chars, code=error.code)
    _capture_candidate(program, error)
    return error


edit_deadline: ContextVar[float | None] = ContextVar("research_canvas_edit_deadline", default=None)


def ensure_edit_budget(minimum_seconds: float = 5) -> None:
    deadline = edit_deadline.get()
    if deadline is not None and deadline - time.monotonic() < minimum_seconds:
        raise CanvasProgramValidationError("budget_exhausted")


def _readonly_dependencies(
    whole: dict[str, str], mutable: set[str], additions: dict[str, str],
) -> dict[str, str]:
    readonly = {name: line for name, line in additions.items() if name not in mutable}
    for name in mutable:
        for dependency, line in reachable_statements(whole, name).items():
            if dependency not in mutable:
                readonly[dependency] = line
    return readonly


async def repair_additions(
    base: dict[str, str],
    additions: dict[str, str],
    error: CanvasProgramValidationError,
    model,
    validator: Callable[[str], Awaitable[list[str]]],
) -> dict[str, str]:
    """Repair newly added presentation declarations, then validate the merged candidate."""
    if not error.retryable:
        raise error
    whole = {**base, **additions}
    if (base.keys() & additions.keys()) - {"root"}:
        raise CanvasProgramValidationError("repair_scope_invalid")
    mutable = {
        name: line for name, line in additions.items()
        if name != "root" and not name.startswith("$") and not _QUERY.search(tokens(line))
    }
    if not mutable:
        raise error
    ensure_edit_budget()
    messages = [
        SystemMessage(content=load_openui_catalog() + """
Repair only the listed new declarations using the exact component catalog. Return those declarations
in GeneratedUI.program with the same names. Keep the intended panels, their content/data,
and existing dependent references. Preserve the same Query and Action calls. Read-only
declarations and diagnostic values are context; never include or edit them in the response.
"""),
        HumanMessage(content=json.dumps({
            **error.model_payload(),
            "invalidNewDeclarations": mutable,
            "readonlyDependencies": _readonly_dependencies(whole, set(mutable), additions),
        }, ensure_ascii=False)),
    ]
    ensure_edit_budget()
    deadline = edit_deadline.get()
    remaining = max(0.0, deadline - time.monotonic()) if deadline is not None else None
    timeout = asyncio.timeout(remaining)
    try:
        async with timeout:
            response = await model.with_structured_output(
                GeneratedUI, method="function_calling", strict=False,
            ).ainvoke(messages)
            proposal = GeneratedUI.model_validate(response).program
            repairs = scoped_patch(proposal, whole, set(mutable), set(whole) - {"root"})
            for name, line in repairs.items():
                expected = Counter(_PANEL.findall(tokens(mutable[name])))
                if expected - Counter(_PANEL.findall(tokens(line))):
                    raise ValueError("Required new presentation components must be preserved.")
            candidate = {**additions, **repairs}
            program = render({**base, **candidate})
            ensure_edit_budget()
            if len(program.encode("utf-16-le", errors="surrogatepass")) // 2 > MAX_CANVAS_PROGRAM_LENGTH:
                raise validation_failure(program, [])
            failures = await validator(program)
            if failures:
                raise validation_failure(program, failures, code="repair_validation_failed")
            return candidate
    except CanvasProgramValidationError:
        raise
    except TimeoutError:
        code = "budget_exhausted" if timeout.expired() else "repair_failed"
        raise CanvasProgramValidationError(code) from None
    except ValueError:
        raise CanvasProgramValidationError("repair_scope_invalid") from None
    except Exception as cause:
        raise CanvasProgramValidationError("repair_failed") from cause
