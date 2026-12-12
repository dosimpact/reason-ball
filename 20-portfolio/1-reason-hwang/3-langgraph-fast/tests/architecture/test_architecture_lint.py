"""Exercise the architecture CLI against isolated source trees without importing them."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

CLI = Path(__file__).resolve().parents[2] / "scripts" / "lint_architecture.py"


def write_source(root: Path, path: str, code: str) -> None:
    file = root / "src" / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(code, encoding="utf-8")


def lint(root: Path, *flags: str, expected: int = 0) -> str:
    result = subprocess.run(
        [sys.executable, str(CLI), "--src", "src", *flags],
        cwd=root,
        check=False,
        text=True,
        capture_output=True,
        timeout=10,
    )
    output = result.stdout + result.stderr
    assert result.returncode == expected, output
    return output


def test_public_api_and_dependency_injection_are_allowed(tmp_path: Path) -> None:
    files = {
        "bootstrap/main.py": "from infrastructure.db import Repository",
        "server/router.py": "from graph.agents.chat import build",
        "graph/agents/chat/__init__.py": "from .composition import build",
        "graph/agents/chat/composition.py": "from .workflow import build",
        "graph/agents/chat/workflow.py": "from .nodes import answer",
        "graph/agents/chat/nodes/answer.py": "from ..tools import search",
        "graph/agents/chat/tools/search.py": "from application.search import execute",
        "graph/agents/chat/middleware/access.py": "from ..policies import allowed",
        "graph/agents/chat/policies/allowed.py": "from ..state import State",
        "graph/agents/chat/state.py": "from typing import TypedDict",
        "infrastructure/db.py": "from application.ports import Search",
        "application/search.py": "from domains.filings import Filing",
        "application/ports.py": "from typing import Protocol",
        "domains/filings.py": "from shared.dates import Day",
        "shared/dates.py": "raise RuntimeError('lint must never execute source')",
    }
    for path, code in files.items():
        write_source(tmp_path, path, code)
    lint(tmp_path, "--strict")


@pytest.mark.parametrize(
    ("path", "code", "rule"),
    [
        (
            "domains/filings.py",
            "def read():\n    import os, server.api as api",
            "ARCH-001",
        ),
        ("infrastructure/db.py", "from server.models import User", "ARCH-002"),
        ("application/search.py", "import infrastructure.db", "ARCH-003"),
        ("graph/agents/chat/nodes/read.py", "import infrastructure.db", "ARCH-004"),
        ("shared/dates.py", "import domains.filings", "ARCH-005"),
        ("server/router.py", "import bootstrap.main", "ARCH-006"),
        ("unknown/module.py", "", "ARCH-007"),
        (
            "graph/agents/chat/nodes/read.py",
            "from ...other.nodes import read",
            "GRAPH-001",
        ),
        (
            "graph/subgraphs/price/workflow.py",
            "from graph.agents.chat import build",
            "GRAPH-002",
        ),
        (
            "graph/agents/chat/tools/find.py",
            "from ..nodes.read import run",
            "GRAPH-003",
        ),
        ("graph/agents/chat/routing/after.py", "import httpx", "GRAPH-004"),
        ("graph/agents/chat/state.py", "from .tools.find import run", "GRAPH-005"),
        ("graph/shared/tools/find.py", "import graph.agents.chat", "GRAPH-006"),
        (
            "server/router.py",
            "from graph.agents.chat.nodes.read import run",
            "GRAPH-007",
        ),
        ("graph/agents/chat/tool/find.py", "", "GRAPH-008"),
        (
            "graph/agents/chat/middleware/auth.py",
            "from ..nodes.read import run",
            "GRAPH-009",
        ),
    ],
)
def test_reports_rule_and_source(
    tmp_path: Path, path: str, code: str, rule: str
) -> None:
    write_source(tmp_path, path, code)
    output = lint(tmp_path, "--strict", expected=1)
    assert rule in output
    assert path in output


def test_from_import_cannot_bypass_graph_public_api(tmp_path: Path) -> None:
    write_source(
        tmp_path, "graph/agents/chat/__init__.py", "from .workflow import build"
    )
    write_source(tmp_path, "graph/agents/chat/workflow.py", "def build(): pass")
    write_source(
        tmp_path, "server/router.py", "from graph.agents.chat import build, workflow"
    )
    output = lint(tmp_path, "--strict", expected=1)
    assert "GRAPH-007" in output
    assert "graph.agents.chat.workflow" in output


def test_import_cycle_through_relative_sibling(tmp_path: Path) -> None:
    write_source(tmp_path, "domains/a.py", "from . import b")
    write_source(tmp_path, "domains/b.py", "from domains.c import value")
    write_source(tmp_path, "domains/c.py", "import domains.a")
    output = lint(tmp_path, "--strict", expected=1)
    assert "ARCH-008" in output


def test_new_legacy_graph_is_not_covered_by_existing_exception(tmp_path: Path) -> None:
    baseline = ("--baseline", "debt.txt")
    write_source(tmp_path, "graph/primary_graphs/chat/workflow.py", "")
    lint(tmp_path, *baseline, "--write-baseline")
    write_source(tmp_path, "graph/primary_graphs/other/workflow.py", "")
    output = lint(tmp_path, *baseline, expected=1)
    assert "ARCH-009 graph/primary_graphs/other" in output


def test_invalid_source_cannot_replace_baseline(tmp_path: Path) -> None:
    debt = tmp_path / "debt.txt"
    debt.write_text("existing\n", encoding="utf-8")
    write_source(tmp_path, "domains/filings.py", "import (")
    output = lint(tmp_path, "--baseline", debt.name, "--write-baseline", expected=2)
    assert "filings.py" in output
    assert debt.read_text(encoding="utf-8") == "existing\n"


def test_baseline_tracks_exact_imports_and_requires_debt_removal(
    tmp_path: Path,
) -> None:
    baseline = ("--baseline", "debt.txt")
    path = "domains/filings.py"
    write_source(tmp_path, path, "import server.api")
    lint(tmp_path, *baseline, "--write-baseline")

    write_source(tmp_path, path, "\n\nimport server.api")
    lint(tmp_path, *baseline)
    assert "ARCH-001" in lint(tmp_path, *baseline, "--strict", expected=1)

    write_source(tmp_path, path, "import server.api\nimport server.models")
    output = lint(tmp_path, *baseline, expected=1)
    assert "server.models" in output

    write_source(tmp_path, path, "")
    lint(tmp_path, *baseline, expected=1)
    lint(tmp_path, *baseline, "--write-baseline")
    lint(tmp_path, *baseline)


def test_namespace_package_is_not_a_public_export(tmp_path: Path) -> None:
    write_source(tmp_path, "graph/agents/chat/nodes/plan.py", "")
    write_source(tmp_path, "server/router.py", "from graph.agents.chat import nodes")
    output = lint(tmp_path, "--strict", expected=1)
    assert "GRAPH-007 server/router.py -> graph.agents.chat.nodes" in output


@pytest.mark.parametrize(
    "code", ["from urllib import request", "from http import client"]
)
def test_routing_rejects_stdlib_network_imports(tmp_path: Path, code: str) -> None:
    write_source(tmp_path, "graph/subgraphs/report/routing/next_step.py", code)
    assert "GRAPH-004" in lint(tmp_path, "--strict", expected=1)


def test_graph_requires_workflow_and_package_api(tmp_path: Path) -> None:
    write_source(tmp_path, "graph/agents/chat/tools/search.py", "")
    output = lint(tmp_path, "--strict", expected=1)
    assert "GRAPH-010 graph/agents/chat/workflow.py" in output
    assert "GRAPH-010 graph/agents/chat/__init__.py" in output


def test_private_subgraph_is_visible_only_to_parent(tmp_path: Path) -> None:
    for package in ["graph/agents/chat", "graph/agents/chat/subgraphs/research"]:
        write_source(tmp_path, package + "/__init__.py", "from .workflow import run")
        write_source(tmp_path, package + "/workflow.py", "def run(): pass")
    write_source(
        tmp_path,
        "graph/agents/chat/nodes/run.py",
        "from ..subgraphs.research import run",
    )
    lint(tmp_path, "--strict")
    write_source(
        tmp_path,
        "server/caller.py",
        "from graph.agents.chat.subgraphs.research import run",
    )
    assert "GRAPH-007 server/caller.py" in lint(tmp_path, "--strict", expected=1)


@pytest.mark.parametrize(
    ("code", "replacement"),
    [
        ("import graph.primary_graphs.chat", "graph.agents"),
        ("from graph import primary_graphs", "graph.agents"),
        ("from graph.subgraph.price import run", "graph.subgraphs"),
        ("from graph import subgraph", "graph.subgraphs"),
        ("from .node.prepare import prepare", "nodes"),
        ("from . import node", "nodes"),
        ("from graph.provider import chat_model", "infrastructure.llm"),
    ],
)
def test_importing_removed_graph_packages_fails(
    tmp_path: Path, code: str, replacement: str
) -> None:
    write_source(tmp_path, "graph/agents/chat/__init__.py", "")
    write_source(tmp_path, "graph/agents/chat/workflow.py", code)
    output = lint(tmp_path, "--strict", expected=1)
    assert "ARCH-009 graph/agents/chat/workflow.py" in output
    assert replacement in output


def test_registry_supports_aliases_and_both_target_formats(tmp_path: Path) -> None:
    write_source(tmp_path, "graph/agents/chat/__init__.py", "")
    write_source(
        tmp_path,
        "graph/agents/chat/workflow.py",
        "from .nodes.read import node\nchat = node\nraise RuntimeError()",
    )
    write_source(tmp_path, "graph/agents/chat/nodes/read.py", "node = object()")
    graphs = {
        "chat": "graph.agents.chat.workflow:chat",
        "legacy_chat": "./src/graph/agents/chat/workflow.py:chat",
    }
    (tmp_path / "langgraph.json").write_text(
        json.dumps({"graphs": graphs}), encoding="utf-8"
    )
    lint(tmp_path, "--strict")


@pytest.mark.parametrize(
    "target",
    [
        "graph.primary_graphs.chat.workflow:chat",
        "./src/graph/subgraph/chat/workflow.py:chat",
        "./src/graph/subgraphs/gone/workflow.py:chat",
        "graph.subgraphs.chat.workflow:missing",
        "graph.subgraphs.chat.workflow",
    ],
)
def test_registry_rejects_stale_targets(tmp_path: Path, target: str) -> None:
    write_source(tmp_path, "graph/subgraphs/chat/__init__.py", "")
    write_source(tmp_path, "graph/subgraphs/chat/workflow.py", "chat = object()")
    (tmp_path / "langgraph.json").write_text(
        json.dumps({"graphs": {"chat": target}}), encoding="utf-8"
    )
    output = lint(tmp_path, "--strict", expected=1)
    assert f"GRAPH-011 langgraph.json graphs.chat -> {target}" in output


def test_layout_check_ignores_baseline_but_not_invalid_paths(tmp_path: Path) -> None:
    write_source(tmp_path, "domains/example.py", "import server.router")
    lint(tmp_path, "--graph-layout")
    write_source(tmp_path, "graph/agents/chat/tools.py", "")
    lint(tmp_path, "--write-baseline", "--baseline", "debt.txt")
    output = lint(tmp_path, "--graph-layout", "--baseline", "debt.txt", expected=1)
    assert "GRAPH-008 graph/agents/chat/tools.py" in output
    assert "ARCH-001" not in output
