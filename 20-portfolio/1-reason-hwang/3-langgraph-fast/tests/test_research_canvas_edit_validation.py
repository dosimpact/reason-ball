import json
import stat
import time

import pytest

from graph.primary_graphs.research_canvas_agent.node.openui import edit_validation
from graph.primary_graphs.research_canvas_agent.schemas import BLOCK_LIMIT_MESSAGE

BASE = {
    "root": "root = Col([existing],3)",
    "existing": 'existing = Card([Text("original")])',
    "shared": 'shared = Query("research_canvas_sec",{ticker:"NVDA"},{rows:[]})',
}
ADDITIONS = {
    "root": "root = Col([existing,quarterly],3)",
    "$issuer": '$issuer = "NVDA"',
    "local": 'local = Query("research_canvas_sec",{ticker:$issuer},{rows:[]})',
    "quarterly": "quarterly = Col([table,Button(\"조회\",Action([@Run(local)]))])",
    "table": 'table = Table(["Period"],@Each(shared.rows,"r",[r.date,r.매출]))',
}
REPAIR = (
    ADDITIONS["quarterly"] + '\n'
    'table = Table(["Period"],@Each(shared.rows,"r",[r.date,r.revenue]))'
)
ERROR = 'Unexpected property near r.매출'


class ScriptedModel:
    def __init__(self, program):
        self.program = program
        self.calls = []

    def with_structured_output(self, schema, *, method, strict):
        assert schema is edit_validation.GeneratedUI
        assert method == "function_calling"
        assert strict is False
        return self

    async def ainvoke(self, messages):
        self.calls.append(messages)
        return {"program": self.program}


@pytest.fixture(autouse=True)
def diagnostic_capture_disabled(monkeypatch):
    monkeypatch.delenv("RESEARCH_CANVAS_DIAGNOSTICS_DIR", raising=False)
    monkeypatch.setattr(edit_validation, "load_openui_catalog", lambda: "Test OpenUI catalog")


@pytest.mark.asyncio
async def test_repairs_only_new_declarations_with_concrete_feedback_and_whole_validation():
    base_before = BASE.copy()
    additions_before = ADDITIONS.copy()
    error = edit_validation.validation_failure(
        edit_validation.render({**BASE, **ADDITIONS}), [ERROR],
    )
    model = ScriptedModel(REPAIR)
    checked = []

    async def validate(program):
        checked.append(program)
        return []

    result = await edit_validation.repair_additions(BASE, ADDITIONS, error, model, validate)
    assert BASE == base_before and ADDITIONS == additions_before
    assert result == {**ADDITIONS, "table": REPAIR.splitlines()[1]}
    assert checked == [edit_validation.render({**BASE, **result})]
    assert len(model.calls) == 1
    assert "Test OpenUI catalog" in model.calls[0][0].content
    prompt = json.loads(model.calls[0][1].content)
    assert prompt["parserErrors"] == [ERROR]
    assert prompt["invalidNewDeclarations"] == {"quarterly": ADDITIONS["quarterly"], "table": ADDITIONS["table"]}
    assert prompt["readonlyDependencies"] == {
        "root": ADDITIONS["root"], "$issuer": ADDITIONS["$issuer"],
        "local": ADDITIONS["local"], "shared": BASE["shared"],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_proposal", [
    REPAIR + '\nexisting = Text("replacement")',
    REPAIR + '\nroot = Col([quarterly],3)',
    REPAIR + '\n$issuer = "AAPL"',
    REPAIR.replace("@Run(local)", "@Run(shared)"),
    REPAIR.replace("Table(", "Text("),
    ADDITIONS["quarterly"],
])
async def test_repair_rejects_scope_or_panel_changes_before_validator(bad_proposal):
    error = edit_validation.validation_failure("invalid candidate", [ERROR])
    model = ScriptedModel(bad_proposal)

    async def validate(_program):
        pytest.fail("Invalid scope must not reach whole-program validation")

    base_before, additions_before = BASE.copy(), ADDITIONS.copy()
    with pytest.raises(edit_validation.CanvasProgramValidationError) as failure:
        await edit_validation.repair_additions(BASE, ADDITIONS, error, model, validate)
    assert failure.value.code == "repair_scope_invalid"
    assert not failure.value.retryable
    assert BASE == base_before and ADDITIONS == additions_before


@pytest.mark.asyncio
async def test_whole_validation_rejection_is_terminal():
    model = ScriptedModel(REPAIR)

    async def validate(_program):
        return ["remaining validator issue"]

    error = edit_validation.validation_failure("invalid candidate", [ERROR])
    with pytest.raises(edit_validation.CanvasProgramValidationError) as failure:
        await edit_validation.repair_additions(BASE, ADDITIONS, error, model, validate)
    assert failure.value.code == "repair_validation_failed"
    assert failure.value.errors == ["remaining validator issue"]
    assert not failure.value.retryable and len(model.calls) == 1


@pytest.mark.asyncio
async def test_repair_stops_before_model_with_expired_budget_or_hard_limit():
    model = ScriptedModel(REPAIR)

    async def validate(_program):
        pytest.fail("Skipping repair must also skip validation")

    error = edit_validation.validation_failure("invalid candidate", [ERROR])
    token = edit_validation.edit_deadline.set(time.monotonic() + 1)
    try:
        with pytest.raises(edit_validation.CanvasProgramValidationError) as failure:
            await edit_validation.repair_additions(BASE, ADDITIONS, error, model, validate)
        assert failure.value.code == "budget_exhausted" and not failure.value.retryable
    finally:
        edit_validation.edit_deadline.reset(token)

    block_limit = edit_validation.validation_failure("candidate", [BLOCK_LIMIT_MESSAGE])
    with pytest.raises(edit_validation.CanvasProgramValidationError) as failure:
        await edit_validation.repair_additions(BASE, ADDITIONS, block_limit, model, validate)
    assert failure.value is block_limit and block_limit.code == "block_limit"
    assert not block_limit.retryable
    assert model.calls == []


def test_failure_logs_only_bounded_metadata_and_capture_is_opt_in(tmp_path, caplog, monkeypatch):
    monkeypatch.chdir(tmp_path)
    secret = "private-token"
    error = edit_validation.validation_failure(f'root = Text("{secret}")', [secret * 100] * 13)
    assert secret not in str(error) and secret not in repr(error) and secret not in caplog.text
    assert len(error.errors) == 12 and len(error.errors[0]) == 600
    assert error.candidateHash in caplog.text
    assert "error_count=13" in caplog.text
    assert list(tmp_path.iterdir()) == []


def test_private_capture_caps_source_errors_and_file_count(tmp_path, monkeypatch):
    directory = tmp_path / "captures"
    monkeypatch.setenv("RESEARCH_CANVAS_DIAGNOSTICS_DIR", str(directory))
    error = edit_validation.validation_failure("😀" * 128_001, ["e" * 700] * 13)
    assert error.code == "program_length_limit" and not error.retryable
    assert error.charCount == 256_002

    capture, = directory.glob("candidate-*.json")
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert stat.S_IMODE(capture.stat().st_mode) == 0o600
    payload = json.loads(capture.read_text())
    assert len(payload["program"].encode()) == 256_000 and payload["truncated"]
    assert payload["candidateHash"] == error.candidateHash
    assert len(payload["parserErrors"]) == 12 and len(payload["parserErrors"][0]) == 600

    for n in range(127):
        (directory / f"candidate-fixture-{n}.json").touch(mode=0o600)
    edit_validation.validation_failure("another candidate", [ERROR])
    assert len(list(directory.iterdir())) == 128


def test_capture_refuses_public_or_unavailable_directory(tmp_path, monkeypatch):
    directory = tmp_path / "public"
    directory.mkdir(mode=0o755)
    monkeypatch.setenv("RESEARCH_CANVAS_DIAGNOSTICS_DIR", str(directory))
    assert edit_validation.validation_failure("candidate", [ERROR]).retryable
    assert list(directory.iterdir()) == []
    unusable = tmp_path / "file"
    unusable.touch()
    monkeypatch.setenv("RESEARCH_CANVAS_DIAGNOSTICS_DIR", str(unusable))
    assert edit_validation.validation_failure("candidate", [ERROR]).retryable


@pytest.mark.asyncio
async def test_provider_timeout_is_separate_from_deadline_exhaustion():
    class TimedOutModel(ScriptedModel):
        async def ainvoke(self, messages):
            self.calls.append(messages)
            raise TimeoutError("private provider detail")

    async def validate(_program):
        pytest.fail("Provider timeout must stop before validation")

    error = edit_validation.validation_failure("invalid candidate", [ERROR])
    with pytest.raises(edit_validation.CanvasProgramValidationError) as failure:
        await edit_validation.repair_additions(BASE, ADDITIONS, error, TimedOutModel(REPAIR), validate)
    assert failure.value.code == "repair_failed"
    assert "private provider detail" not in str(failure.value)
