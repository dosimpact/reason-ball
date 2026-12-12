"""Check package and graph boundaries without importing application code."""

import argparse
import ast
import json
import symtable
from collections import defaultdict
from importlib.util import resolve_name
from pathlib import Path

from graph_rules import (
    LEGACY,
    check_import,
    check_path,
    legacy_import,
    missing_entrypoints,
)

ROOT = Path(__file__).resolve().parents[1]
# These graph boundaries have no migration exceptions.
GRAPH_LAYOUT = {
    "ARCH-009",
    "GRAPH-001",
    "GRAPH-002",
    "GRAPH-006",
    "GRAPH-007",
    "GRAPH-008",
    "GRAPH-010",
    "GRAPH-011",
}
# Allowed cross-layer dependencies. Intra-layer graph rules are checked separately.
LAYERS = {
    "domains": ("ARCH-001", {"shared"}),
    "infrastructure": ("ARCH-002", {"application", "domains", "shared", "settings"}),
    "application": ("ARCH-003", {"domains", "shared"}),
    "graph": ("ARCH-004", {"application", "domains", "shared"}),
    "shared": ("ARCH-005", set()),
    "server": ("ARCH-006", {"graph", "application", "shared", "settings"}),
    "settings": ("ARCH-005", {"shared"}),
    "bootstrap": ("", set()),
}


def module_name(path: Path) -> str:
    name = path.parent if path.name == "__init__.py" else path.with_suffix("")
    return ".".join(name.parts)


def imports(tree, package, modules):
    """Resolve 'from . import child' to the child module, ordinary symbols to their owner."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                child = f"{base}.{alias.name}"
                is_module = (
                    child in modules
                    or child in {"urllib.request", "http.client"}
                    or (alias.name in {*LEGACY, "provider"} and legacy_import(child))
                )
                yield node.lineno, child if is_module else base


def registry_errors(root: Path, paths: list[Path]):
    catalog = root.parent / "langgraph.json"
    if not catalog.exists() and root.resolve() != ROOT / "src":
        return  # Isolated source trees may omit the deployment catalog.
    config = json.loads(catalog.read_text(encoding="utf-8"))
    graphs = config.get("graphs") if isinstance(config, dict) else None
    if not isinstance(graphs, dict) or not graphs:
        raise ValueError("langgraph.json must define a non-empty graphs mapping")

    workflows = {}
    for path in paths:
        if (
            len(path.parts) == 4
            and path.name == "workflow.py"
            and path.parts[:2] in {("graph", "agents"), ("graph", "subgraphs")}
        ):
            workflows[module_name(path)] = workflows[f"./src/{path.as_posix()}"] = path
    for name, target in graphs.items():
        module, _, symbol = str(target).partition(":")
        key = f"GRAPH-011 langgraph.json graphs.{name} -> {target}"
        path = workflows.get(module)
        if path is None:
            yield key, "Register an existing agents/ or subgraphs/ workflow.py"
            continue
        # Check top-level bindings without executing a graph or its model clients.
        table = symtable.symtable(
            (root / path).read_text(encoding="utf-8"), str(path), "exec"
        )
        if not any(
            item.get_name() == symbol and (item.is_assigned() or item.is_imported())
            for item in table.get_symbols()
        ):
            yield key, f"Missing graph export in {path}"


def layer_errors(source, target):
    origin = source.split(".")[0]
    destination = target.split(".")[0]
    if origin not in LAYERS or origin == "bootstrap" or destination == origin:
        return
    rule, allowed = LAYERS[origin]
    if destination in LAYERS and destination not in allowed:
        yield rule, f"{origin} cannot depend on {destination}"


def legacy_paths(path):
    if path.parts[0] != "graph":
        return
    for index, part in enumerate(path.parts[:-1]):
        if part in LEGACY:
            # Track each old graph separately so new graphs cannot use an old root.
            depth = index + (1 if part == "node" else 2)
            yield (
                "/".join(path.parts[:depth]),
                f"use {LEGACY[part]}/ instead of {part}/",
            )


def reaches(edges, start, goal):
    pending = [start]
    visited = set()
    while pending:
        current = pending.pop()
        if current == goal:
            return True
        if current not in visited:
            visited.add(current)
            pending.extend(edges.get(current, ()))
    return False


def scan(root: Path) -> dict[str, str]:
    paths = sorted(p.relative_to(root) for p in root.rglob("*.py"))
    if not paths:
        raise ValueError(f"No Python sources in {root}")
    modules = {module_name(path) for path in paths}
    modules.update(
        ".".join(parent.parts)
        for path in paths
        for parent in path.parents
        if parent.parts
    )
    findings = {
        f"GRAPH-010 {entry}": detail
        for entry, detail in missing_entrypoints({path.as_posix() for path in paths})
    }
    findings.update(registry_errors(root, paths))
    edges = defaultdict(dict)
    for path in paths:
        source = module_name(path)
        relative = path.as_posix()
        if source.split(".")[0] not in LAYERS:
            findings[f"ARCH-007 {relative}"] = "unknown source layer"
        for directory, detail in legacy_paths(path):
            findings[f"ARCH-009 {directory}"] = detail
        for rule, detail in check_path(relative):
            findings[f"{rule} {relative}"] = detail
        tree = ast.parse((root / path).read_bytes(), filename=relative)
        package = ".".join(path.parent.parts)
        for line, target in imports(tree, package, modules):
            if target in modules:
                edges[source][target] = (relative, line)
            errors = [*layer_errors(source, target), *check_import(relative, target)]
            for rule, detail in errors:
                findings[f"{rule} {relative} -> {target}"] = f"line {line}, {detail}"

    # Record each cyclic edge, so a second cycle in an existing group is visible.
    for source, targets in edges.items():
        for target, (relative, line) in targets.items():
            if reaches(edges, target, source):
                findings[f"ARCH-008 {relative} -> {target}"] = (
                    f"line {line}, circular import"
                )
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, default=ROOT / "src")
    parser.add_argument(
        "--baseline", type=Path, default=ROOT / "scripts/architecture-baseline.txt"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--graph-layout",
        action="store_true",
        help="Check graph layout, package boundaries and registration without a baseline",
    )
    mode.add_argument("--strict", action="store_true", help="Report all violations")
    mode.add_argument(
        "--write-baseline",
        action="store_true",
        help="Snapshot current violations for review",
    )
    args = parser.parse_args()
    try:
        findings = scan(args.src)
        if args.graph_layout:
            findings = {
                key: detail
                for key, detail in findings.items()
                if key.split()[0] in GRAPH_LAYOUT
            }
        if args.write_baseline:
            args.baseline.write_text(
                "".join(f"{key}\n" for key in sorted(findings)), encoding="utf-8"
            )
            print(
                f"Wrote {len(findings)} violations to {args.baseline}. Review the diff."
            )
            return 0
        known = (
            set()
            if args.strict or args.graph_layout
            else set(args.baseline.read_text(encoding="utf-8").splitlines())
        )
    except (ImportError, SyntaxError, OSError, ValueError) as error:
        parser.error(str(error))

    new = findings.keys() - known
    stale = known - findings.keys()
    for key in sorted(new):
        print(f"{key} ({findings[key]})")
    for key in sorted(stale):
        print(f"Stale baseline entry, remove: {key}")
    print(
        f"Architecture: {len(new)} violations, {len(stale)} stale, {len(known & findings.keys())} known."
    )
    return int(bool(new or stale))


if __name__ == "__main__":
    raise SystemExit(main())
