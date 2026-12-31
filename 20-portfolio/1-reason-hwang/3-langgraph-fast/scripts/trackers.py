"""Local CLI for tracker legacy import, collection, validation, publish, and rollback.

Usage:
  uv run --extra trackers python scripts/trackers.py import-legacy --source <legacy-root> --work-dir <work-dir>
  uv run --extra trackers python scripts/trackers.py collect --work-dir <work-dir> --project gold|copper|btc|all
  uv run --extra trackers python scripts/trackers.py validate --snapshot-dir <dir>
  uv run --extra trackers python scripts/trackers.py publish --work-dir <work-dir> --data-dir <TRACKERS_DATA_DIR> [--snapshot-id <id>]
  uv run --extra trackers python scripts/trackers.py rollback --data-dir <TRACKERS_DATA_DIR> --snapshot-id <id>
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from domains.trackers.snapshot import (
    build_manifest,
    publish_snapshot,
    rollback_snapshot,
    validate_snapshot_dir,
)


def _copy_if_exists(src: Path, dst: Path) -> None:
    if src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _export_gold_web_metadata(source: Path, gold_dst: Path) -> None:
    """Export Gold's TS metadata (decisionVersions, sourceCatalog, causal groups) into JSON."""
    import subprocess

    web_src = source / "web" / "src"
    if not web_src.is_dir():
        return
    tsx_bin = ROOT.parent / "1-fe-host" / "node_modules" / ".bin" / "tsx"
    if not tsx_bin.is_file():
        return
    script = (
        "const fs = require('node:fs');"
        "const path = require('node:path');"
        "(async () => {"
        "  const [webSrc, outDir] = process.argv.slice(1);"
        "  const dec = await import('file://' + path.join(webSrc, 'decisionVersions.ts'));"
        "  const cat = await import('file://' + path.join(webSrc, 'sourceCatalog.ts'));"
        "  const versions = dec.DECISION_VERSIONS ?? [];"
        "  fs.writeFileSync(path.join(outDir, 'decisionVersions.json'), JSON.stringify({ versions }, null, 2) + '\\n');"
        "  const defs = cat.sourceDefinitions ?? {};"
        "  const timing = cat.sourceTiming ?? {};"
        "  const indicators = Object.entries(defs).map(([key, d]) => {"
        "    const t = timing[key] ?? {};"
        "    return { key, name: d.label, source: d.source, url: d.url, unit: d.unit, frequency: d.frequency,"
        "      group: t.group ?? 'coincident', timingLabel: t.label ?? '', marketLag: t.marketLag ?? '',"
        "      releaseLag: t.releaseLag ?? '', note: t.note ?? '', order: t.order ?? 99 };"
        "  });"
        "  indicators.sort((a, b) => a.order - b.order);"
        "  fs.writeFileSync(path.join(outDir, 'sources.json'), JSON.stringify({ indicators }, null, 2) + '\\n');"
        "})().catch(e => { console.error(e); process.exit(1); });"
    )
    res = subprocess.run([str(tsx_bin), "-e", script, str(web_src), str(gold_dst)], check=False, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"Warning: could not export gold TS metadata: {res.stderr.strip()}", file=sys.stderr)
        return

    causal_path = gold_dst / "causalPaths.json"
    if causal_path.is_file():
        causal = json.loads(causal_path.read_text(encoding="utf-8"))
        labels = {
            "debt": ("연방채무 / GDP", "source", "#d4a778"),
            "interest": ("이자 지출 / GDP", "source", "#d4a778"),
            "term": ("10년 기간 프리미엄", "source", "#d4a778"),
            "nominal": ("10년 명목금리", "source", "#d4a778"),
            "bei": ("10년 BEI", "source", "#e6b86a"),
            "pce": ("PCE 물가지수", "source", "#e6b86a"),
            "core_pce": ("근원 PCE", "source", "#e6b86a"),
            "real": ("10년 실질금리", "source", "#aa91e2"),
            "dollar": ("광의 달러 지수", "source", "#81b9ce"),
            "vix": ("VIX", "source", "#e4a16e"),
            "nasdaq": ("나스닥 100", "source", "#e57c85"),
            "central": ("중앙은행 순매수", "source", "#a3c784"),
            "etf": ("금 ETF 순유입", "auxiliary", "#80cba8"),
            "gold": ("GOLD", "outcome", "#efc575"),
        }
        series_keys = causal.get("seriesKeys", {})
        if not causal.get("nodes"):
            causal["nodes"] = [
                {
                    "id": nid,
                    "title": labels.get(nid, (nid, "source", "#94a3b8"))[0],
                    "label": labels.get(nid, (nid, "source", "#94a3b8"))[0],
                    "kind": labels.get(nid, (nid, "source", "#94a3b8"))[1],
                    "tone": labels.get(nid, (nid, "source", "#94a3b8"))[2],
                    "seriesKey": series_keys.get(nid),
                }
                for nid in series_keys
            ]
        for edge in causal.get("edges", []):
            edge.setdefault("id", f"{edge['source']}-{edge['target']}")
        causal.setdefault("groups", [
            {"id": "real", "label": "실질금리·물가 경로", "detail": "PCE·근원 PCE·BEI·명목금리·실질금리", "edgeIds": ["debt-term", "interest-term", "term-nominal", "nominal-real", "pce-bei", "core_pce-bei", "bei-real", "real-gold"]},
            {"id": "dollar", "label": "달러 경로", "detail": "광의 달러 지수와 금 가격", "edgeIds": ["dollar-gold"]},
            {"id": "haven", "label": "안전자산 경로", "detail": "나스닥·VIX와 안전자산 수요", "edgeIds": ["nasdaq-vix", "vix-gold"]},
            {"id": "demand", "label": "구조적·수급 경로", "detail": "중앙은행 순매수와 금 ETF", "edgeIds": ["central-gold", "gold-etf"]},
        ])
        causal_path.write_text(json.dumps(causal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cmd_import_legacy(args: argparse.Namespace) -> int:
    """Import read-only legacy 2-gold-tracker files into a local work directory."""
    source = Path(args.source).resolve()
    work_dir = Path(args.work_dir).resolve()
    if not (source / "projects" / "registry.json").is_file():
        print(f"Error: legacy registry not found under {source}", file=sys.stderr)
        return 1
    work_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "projects" / "registry.json", work_dir / "registry.json")

    gold_dst = work_dir / "gold"
    gold_data = gold_dst / "data"
    gold_data.mkdir(parents=True, exist_ok=True)
    _copy_if_exists(source / "projects" / "gold" / "project.json", gold_dst / "project.json")
    _copy_if_exists(source / "web" / "src" / "causalPaths.json", gold_dst / "causalPaths.json")
    for name in (
        "gold_context_latest.json",
        "gold_demand_monthly.csv",
        "gold_demand_sources.json",
        "gold_macro_daily.csv",
        "gold_macro_latest.json",
        "gold_macro_metadata.json",
        "gold_score_history.json",
        "gold_score_reference.json",
        "gold_score_reference_current.json",
        "gold_score_reference_five_axis.json",
        "gold_series_history.json",
    ):
        _copy_if_exists(source / "server" / "data" / name, gold_data / name)

    download_src = source / "server" / "download"
    if download_src.is_dir():
        shutil.copytree(download_src, gold_dst / "download", dirs_exist_ok=True)

    # Export gold TypeScript metadata (decisionVersions, sourceCatalog) when legacy web/src exists.
    _export_gold_web_metadata(source, gold_dst)

    for pid in ("copper", "btc"):
        src_pdir = source / "projects" / pid
        dst_pdir = work_dir / pid
        if not src_pdir.is_dir():
            continue
        for fname in ("project.json", "sources.json", "causalPaths.json", "decisionVersions.json"):
            _copy_if_exists(src_pdir / fname, dst_pdir / fname)
        src_pdata = src_pdir / "data"
        dst_pdata = dst_pdir / "data"
        dst_pdata.mkdir(parents=True, exist_ok=True)
        for fname in ("series_history.json", "correlations.json", "manual_observations.csv", "model_comparison.json"):
            _copy_if_exists(src_pdata / fname, dst_pdata / fname)

    print(f"Imported legacy data into {work_dir}")
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    from dotenv import load_dotenv

    from domains.trackers.collectors.generic import collect_generic_workspace
    from domains.trackers.collectors.gold import collect_gold_workspace

    load_dotenv(ROOT / ".env")
    work_dir = Path(args.work_dir).resolve()
    targets = ["gold", "copper", "btc"] if args.project == "all" else [args.project]
    for project_id in targets:
        if project_id == "gold":
            result = collect_gold_workspace(work_dir, years=args.years or 3)
            print(f"[gold] collected rows={result['rows']} errors={list(result['errors'].keys())}")
        else:
            result = collect_generic_workspace(work_dir, project_id, years=args.years or 5)
            print(f"[{project_id}] collected series={len(result['series'])} errors={list(result['errors'].keys())}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    snapshot_dir = Path(args.snapshot_dir).resolve()
    manifest = validate_snapshot_dir(snapshot_dir)
    print(f"Valid snapshot: {manifest['snapshotId']} ({len(manifest['projects'])} projects, {len(manifest['files'])} files)")
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    from domains.trackers.collectors.generic import write_generic_snapshot_artifacts
    from domains.trackers.collectors.gold import write_gold_snapshot_artifacts

    work_dir = Path(args.work_dir).resolve()
    data_dir = Path(args.data_dir).resolve()
    registry = json.loads((work_dir / "registry.json").read_text(encoding="utf-8"))
    projects = registry.get("projects", [])
    default_project = registry.get("defaultProject", "gold")
    snapshot_id = args.snapshot_id or datetime.now(UTC).strftime("snap-%Y%m%dT%H%M%SZ")

    with tempfile.TemporaryDirectory(prefix="tracker-build-") as tmp:
        stage = Path(tmp) / snapshot_id
        stage.mkdir(parents=True, exist_ok=True)
        for entry in projects:
            pid = entry["id"]
            out_pdir = stage / "projects" / pid
            if entry.get("mode") == "gold-legacy":
                write_gold_snapshot_artifacts(work_dir, out_pdir)
            else:
                write_generic_snapshot_artifacts(work_dir, pid, out_pdir)
        build_manifest(stage, snapshot_id=snapshot_id, default_project=default_project, projects=projects)
        manifest = publish_snapshot(stage, data_dir)
    print(f"Published snapshot {manifest['snapshotId']} to {data_dir}")
    return 0


def cmd_rollback(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir).resolve()
    manifest = rollback_snapshot(args.snapshot_id, data_dir)
    print(f"Rolled back current snapshot to {manifest['snapshotId']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Macro trackers CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_import = sub.add_parser("import-legacy", help="Copy legacy 2-gold-tracker files into work dir")
    p_import.add_argument("--source", required=True)
    p_import.add_argument("--work-dir", required=True)
    p_import.set_defaults(func=cmd_import_legacy)

    p_collect = sub.add_parser("collect", help="Collect upstream market/macro data into work dir")
    p_collect.add_argument("--work-dir", required=True)
    p_collect.add_argument("--project", choices=("gold", "copper", "btc", "all"), default="all")
    p_collect.add_argument("--years", type=int, default=None)
    p_collect.set_defaults(func=cmd_collect)

    p_validate = sub.add_parser("validate", help="Validate a built snapshot directory")
    p_validate.add_argument("--snapshot-dir", required=True)
    p_validate.set_defaults(func=cmd_validate)

    p_publish = sub.add_parser("publish", help="Build, validate, and atomically publish a snapshot")
    p_publish.add_argument("--work-dir", required=True)
    p_publish.add_argument("--data-dir", required=True)
    p_publish.add_argument("--snapshot-id", default=None)
    p_publish.set_defaults(func=cmd_publish)

    p_rollback = sub.add_parser("rollback", help="Atomically switch current.json back to an existing snapshot")
    p_rollback.add_argument("--data-dir", required=True)
    p_rollback.add_argument("--snapshot-id", required=True)
    p_rollback.set_defaults(func=cmd_rollback)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
