"""LangGraph slice layout and dependency rules. Inputs are relative to src/."""

from __future__ import annotations

AGENTS = {"agents", "primary_graphs"}
SUBGRAPHS = {"subgraphs", "subgraph"}
GROUPS = AGENTS | SUBGRAPHS
LEGACY = {"primary_graphs": "agents", "subgraph": "subgraphs", "node": "nodes"}
MODULES = {"workflow.py", "composition.py", "state.py", "schemas.py", "__init__.py"}
COMPONENTS = {
    "nodes",
    "node",
    "tools",
    "middleware",
    "routing",
    "prompts",
    "policies",
    "presentation",
}
IO_MODULES = {
    "infrastructure",
    "httpx",
    "requests",
    "aiohttp",
    "urllib3",
    "socket",
    "psycopg",
    "asyncpg",
    "sqlalchemy",
    "neo4j",
    "sqlite3",
    "redis",
    "yfinance",
    "openai",
    "langchain_openai",
}
# Allowed dependencies between components, in addition to their own helpers.
CONTRACTS = {"state", "schemas"}
ALLOWED = {
    "workflow": CONTRACTS | {"nodes", "routing", "composition"},
    "nodes": CONTRACTS | {"tools", "prompts", "policies", "presentation", "routing"},
    "tools": CONTRACTS | {"policies"},
    "middleware": CONTRACTS | {"policies"},
    "routing": CONTRACTS | {"policies"},
    "policies": CONTRACTS,
    "prompts": CONTRACTS,
    "presentation": CONTRACTS,
    "state": CONTRACTS,
    "schemas": CONTRACTS,
}

Finding = tuple[str, str]
Parts = tuple[str, ...]


def _slice(parts: Parts) -> Parts:
    """Return the owning graph, including any private nested subgraphs."""
    if len(parts) < 3 or parts[0] != "graph" or parts[1] not in GROUPS:
        return ()
    end = 3
    while len(parts) >= end + 2 and parts[end] in SUBGRAPHS:
        end += 2
    return parts[:end]


def legacy_import(module: str) -> str | None:
    """Resolve obsolete graph paths even after their packages have been removed."""
    parts = tuple(module.split("."))
    if parts[:2] == ("graph", "provider"):
        return "infrastructure.llm"
    if len(parts) < 2 or parts[0] != "graph":
        return None
    if parts[1] in {"primary_graphs", "subgraph"}:
        return f"graph.{LEGACY[parts[1]]}"
    if parts[1] in GROUPS | {"shared"}:
        # A node symbol exported by e.g. nodes/read.py is not a legacy directory.
        start = 2 if parts[1] == "shared" else 3
        for index in range(start, len(parts), 2):
            if parts[index] in {"node", "subgraph"}:
                return LEGACY[parts[index]]
            if parts[index] != "subgraphs":
                break
    return None


def missing_entrypoints(paths: set[str]):
    """A graph has a workflow and a package API, with optional component folders."""
    owners = {_slice(tuple(path.split("/")[:-1])) for path in paths}
    for owner in sorted(owners):
        if not owner:
            continue
        for file in ("workflow.py", "__init__.py"):
            entry = "/".join((*owner, file))
            if entry not in paths:
                yield entry, "Graph packages need workflow.py and __init__.py"


def check_path(path: str) -> list[Finding]:
    """Check Python files without requiring empty component directories."""
    parts = tuple(path.split("/"))
    if parts[0] != "graph":
        return []
    if len(parts) == 2:
        if parts[-1] in {"__init__.py", "registry.py", "identifiers.py"}:
            return []
        return [("GRAPH-008", "Put graph code under agents/, subgraphs/ or shared/")]
    if parts[1] == "provider":
        return [("GRAPH-008", "Place external providers in infrastructure/")]
    if parts[1] == "shared":
        if parts[2] in COMPONENTS | {
            "state",
            "messages",
            "cache",
            "value_objects",
            "__init__.py",
            "prompt_loader.py",
        }:
            return []
        return [("GRAPH-008", "Use a shared graph component directory")]
    if parts[1] not in GROUPS:
        return [
            ("GRAPH-008", "Unknown graph group. Use agents/, subgraphs/ or shared/")
        ]
    owner = _slice(parts[:-1])
    if not owner or parts[len(owner)] in SUBGRAPHS:
        if parts[-1] == "__init__.py":
            return []
        return [("GRAPH-008", "Each graph must have its own package directory")]
    tail = parts[len(owner) :]
    if len(tail) == 1 and tail[0] in MODULES:
        return []
    if len(tail) >= 2 and tail[0] in COMPONENTS:
        return []
    return [
        (
            "GRAPH-008",
            "Use workflow.py, composition.py, state.py, schemas.py or a component directory",
        )
    ]


def _component(parts: Parts, owner: Parts) -> str:
    if owner:
        tail = parts[len(owner) :]
    elif parts[:2] == ("graph", "shared"):
        tail = parts[2:]
    else:
        return ""
    name = tail[0] if tail else ""
    return {"node": "nodes", "prompt": "prompts"}.get(name, name)


def _boundary(
    source: Parts, target: Parts, origin: Parts, destination: Parts
) -> Finding | None:
    if source[:2] == ("graph", "shared") and len(target) > 1 and target[1] in GROUPS:
        return (
            "GRAPH-006",
            "Shared graph components cannot depend on agents or subgraphs",
        )
    if not destination or destination == origin:
        return None
    if origin and destination[1] in AGENTS:
        if origin[1] in SUBGRAPHS or len(origin) > 3:
            if destination[: len(origin)] != origin:
                return (
                    "GRAPH-002",
                    "Subgraphs cannot depend on their parent or another agent",
                )
        elif origin[:3] != destination[:3]:
            return (
                "GRAPH-001",
                "Extract reusable agent behavior to a subgraph or shared component",
            )
    if len(destination) > 3 and destination[:-2] != origin:
        return "GRAPH-007", "Private subgraphs belong to their parent graph"
    if target != destination:
        return "GRAPH-007", f"Import the public API from {'.'.join(destination)}"
    return None


def check_import(source: str, target: str) -> list[Finding]:
    """Check one resolved import. The target is a dotted module, excluding symbols."""
    if replacement := legacy_import(target):
        return [("ARCH-009", f"Use {replacement} instead of the legacy graph path")]
    src = tuple(source.removesuffix(".py").split("/"))
    dst = tuple(target.split("."))
    origin, destination = _slice(src), _slice(dst)
    if dst[0] == "graph":
        boundary = _boundary(src, dst, origin, destination)
        if boundary:
            return [boundary]

    role = _component(src, origin)
    dependency = _component(dst, destination)
    if role not in ALLOWED:
        return []
    if dst[0] in IO_MODULES or target.startswith(("urllib.request", "http.client")):
        code = "GRAPH-004" if role == "routing" else "GRAPH-009"
        return [(code, f"Move direct I/O out of {role} into an infrastructure adapter")]
    if role in CONTRACTS | {"routing", "policies", "prompts"} and (
        dst[0] == "application" or dst[:2] == ("graph", "provider")
    ):
        return [("GRAPH-009", f"Keep application execution out of {role}")]
    if (
        destination
        and destination != origin
        and role
        in CONTRACTS | {"routing", "policies", "prompts", "tools", "middleware"}
    ):
        return [("GRAPH-009", f"Keep subgraph orchestration out of {role}")]
    if dependency == role or dependency in ALLOWED[role]:
        return []
    if dependency not in ALLOWED and dependency != "composition":
        return []
    if role == "tools" and dependency in {"nodes", "workflow"}:
        return [("GRAPH-003", "Tools call use cases, never nodes or workflows")]
    if role in CONTRACTS:
        return [("GRAPH-005", "State and schemas cannot import executable components")]
    return [("GRAPH-009", f"{role} cannot depend on {dependency}")]
