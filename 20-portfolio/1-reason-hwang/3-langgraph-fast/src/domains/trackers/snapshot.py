"""Immutable versioned snapshot store and integrity verifier for trackers.

HTTP handlers must only call the read-only helpers in this module.
Staging, validation, and atomic pointer swaps are reserved for the local CLI.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SNAPSHOT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
PROJECT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
SERIES_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
PAIR_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
ALLOWED_YEARS = (1, 3, 5, 10)
ALLOWED_LAGS = (0, 1)


class TrackerStoreError(Exception):
    """Base error mapped to HTTP status codes by the server boundary."""

    status_code: int = 503


class TrackerNotFoundError(TrackerStoreError):
    status_code = 404


class TrackerValidationError(TrackerStoreError):
    status_code = 422


class TrackerUnavailableError(TrackerStoreError):
    status_code = 503


def trackers_data_dir(override: Path | str | None = None) -> Path:
    raw = override if override is not None else os.getenv("TRACKERS_DATA_DIR", "").strip()
    if not raw:
        raise TrackerUnavailableError("Tracker data directory is not configured")
    path = Path(raw).expanduser()
    if not path.is_dir():
        raise TrackerUnavailableError("Tracker data directory is unavailable")
    return path.resolve()


def _safe_snapshot_id(snapshot_id: str) -> str:
    if not SNAPSHOT_ID_RE.fullmatch(snapshot_id):
        raise TrackerValidationError("Invalid snapshotId format")
    return snapshot_id


def _safe_project_id(project_id: str) -> str:
    if not PROJECT_ID_RE.fullmatch(project_id):
        raise TrackerNotFoundError("Project not found")
    return project_id


def _reject_nan(value: str) -> Any:
    raise ValueError(f"Non-finite JSON constant: {value}")


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_nan)
    except FileNotFoundError as exc:
        raise TrackerNotFoundError("Snapshot artifact not found") from exc
    except (OSError, ValueError) as exc:
        raise TrackerUnavailableError("Snapshot artifact is unreadable or corrupted") from exc


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ensure_within(base: Path, target: Path) -> Path:
    resolved_base = base.resolve()
    resolved_target = target.resolve()
    if not resolved_target.is_relative_to(resolved_base):
        raise TrackerUnavailableError("Snapshot path escapes root directory")
    return resolved_target


def snapshot_root(data_dir: Path, snapshot_id: str) -> Path:
    sid = _safe_snapshot_id(snapshot_id)
    snapshots_dir = data_dir / "snapshots"
    if not snapshots_dir.is_dir():
        raise TrackerNotFoundError("Snapshot not found")
    target = _ensure_within(snapshots_dir, snapshots_dir / sid)
    if not target.is_dir():
        raise TrackerNotFoundError("Snapshot not found")
    return target


def read_current_pointer(override: Path | str | None = None) -> dict[str, Any]:
    data_dir = trackers_data_dir(override)
    pointer_path = data_dir / "current.json"
    if not pointer_path.is_file():
        raise TrackerUnavailableError("No published tracker snapshot")
    pointer = _read_json(pointer_path)
    if not isinstance(pointer, dict) or not isinstance(pointer.get("snapshotId"), str):
        raise TrackerUnavailableError("Current snapshot pointer is invalid")
    sid = pointer["snapshotId"]
    if not SNAPSHOT_ID_RE.fullmatch(sid):
        raise TrackerUnavailableError("Current snapshot pointer has invalid snapshotId")
    manifest = load_manifest(sid, override=data_dir)
    if manifest.get("snapshotId") != sid:
        raise TrackerUnavailableError("Current snapshot manifest mismatch")
    return manifest


def load_manifest(snapshot_id: str, override: Path | str | None = None) -> dict[str, Any]:
    data_dir = trackers_data_dir(override)
    root = snapshot_root(data_dir, snapshot_id)
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise TrackerUnavailableError("Snapshot manifest missing")
    manifest = _read_json(manifest_path)
    if not isinstance(manifest, dict):
        raise TrackerUnavailableError("Snapshot manifest is invalid")
    if manifest.get("snapshotId") != snapshot_id:
        raise TrackerUnavailableError("Snapshot manifest ID mismatch")
    projects = manifest.get("projects")
    files = manifest.get("files")
    if not isinstance(projects, list) or not isinstance(files, dict):
        raise TrackerUnavailableError("Snapshot manifest schema invalid")
    return manifest


def _project_entry(manifest: dict[str, Any], project_id: str) -> dict[str, Any]:
    pid = _safe_project_id(project_id)
    for item in manifest.get("projects", []):
        if isinstance(item, dict) and item.get("id") == pid:
            return item
    raise TrackerNotFoundError(f"Project '{pid}' not found in snapshot")


def _artifact_path(
    snapshot_id: str,
    relpath: str,
    override: Path | str | None = None,
) -> Path:
    data_dir = trackers_data_dir(override)
    manifest = load_manifest(snapshot_id, override=data_dir)
    expected_hash = manifest["files"].get(relpath)
    if not isinstance(expected_hash, str):
        raise TrackerNotFoundError("Requested artifact is not published in this snapshot")
    root = snapshot_root(data_dir, snapshot_id)
    path = _ensure_within(root, root / relpath)
    if not path.is_file():
        raise TrackerUnavailableError("Published artifact file is missing")
    if _sha256_file(path) != expected_hash:
        raise TrackerUnavailableError("Published artifact checksum mismatch")
    return path


def read_projects(override: Path | str | None = None) -> dict[str, Any]:
    manifest = read_current_pointer(override)
    return {
        "snapshotId": manifest["snapshotId"],
        "publishedAt": manifest.get("publishedAt"),
        "defaultProject": manifest.get("defaultProject", "gold"),
        "projects": manifest["projects"],
    }


def read_project(
    project_id: str,
    snapshot_id: str,
    override: Path | str | None = None,
) -> dict[str, Any]:
    manifest = load_manifest(snapshot_id, override=override)
    entry = _project_entry(manifest, project_id)
    path = _artifact_path(snapshot_id, f"projects/{entry['id']}/project.json", override=override)
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise TrackerUnavailableError("Project payload is invalid")
    return {"snapshotId": snapshot_id, "publishedAt": manifest.get("publishedAt"), **payload}


def read_series(
    project_id: str,
    snapshot_id: str,
    key: str | None = None,
    override: Path | str | None = None,
) -> dict[str, Any]:
    manifest = load_manifest(snapshot_id, override=override)
    entry = _project_entry(manifest, project_id)
    path = _artifact_path(snapshot_id, f"projects/{entry['id']}/series.json", override=override)
    payload = _read_json(path)
    if not isinstance(payload, dict) or not isinstance(payload.get("series"), dict):
        raise TrackerUnavailableError("Series payload is invalid")
    if key is not None:
        if not SERIES_KEY_RE.fullmatch(key):
            raise TrackerNotFoundError("Series key not found")
        item = payload["series"].get(key)
        if item is None:
            raise TrackerNotFoundError(f"Series '{key}' not found")
        return {
            "snapshotId": snapshot_id,
            "project": entry["id"],
            "generated_at": payload.get("generated_at"),
            "key": key,
            "series": item,
        }
    return {"snapshotId": snapshot_id, **payload}


def read_history_csv(
    project_id: str,
    snapshot_id: str,
    override: Path | str | None = None,
) -> str:
    manifest = load_manifest(snapshot_id, override=override)
    entry = _project_entry(manifest, project_id)
    if entry.get("mode") != "gold-legacy":
        raise TrackerNotFoundError("Daily CSV history is only available for gold-legacy projects")
    path = _artifact_path(snapshot_id, f"projects/{entry['id']}/history.csv", override=override)
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TrackerUnavailableError("History CSV is unreadable") from exc


def read_score_history(
    project_id: str,
    snapshot_id: str,
    override: Path | str | None = None,
) -> dict[str, Any]:
    manifest = load_manifest(snapshot_id, override=override)
    entry = _project_entry(manifest, project_id)
    path = _artifact_path(
        snapshot_id, f"projects/{entry['id']}/score_history.json", override=override
    )
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise TrackerUnavailableError("Score history payload is invalid")
    return {"snapshotId": snapshot_id, "project": entry["id"], **payload}


def _strip_pair_observations(item: dict[str, Any]) -> dict[str, Any]:
    cleaned = {k: v for k, v in item.items() if k != "observations"}
    for variant_field in ("gold_variants", "target_variants"):
        if isinstance(cleaned.get(variant_field), dict):
            cleaned[variant_field] = {
                name: {k: v for k, v in variant.items() if k != "observations"}
                for name, variant in cleaned[variant_field].items()
                if isinstance(variant, dict)
            }
    return cleaned


def read_correlations(
    project_id: str,
    snapshot_id: str,
    pair: str | None = None,
    override: Path | str | None = None,
) -> dict[str, Any]:
    manifest = load_manifest(snapshot_id, override=override)
    entry = _project_entry(manifest, project_id)
    path = _artifact_path(
        snapshot_id, f"projects/{entry['id']}/correlations.json", override=override
    )
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise TrackerUnavailableError("Correlations payload is invalid")
    pairs = payload.get("pairs", [])
    if not isinstance(pairs, list):
        raise TrackerUnavailableError("Correlations pairs invalid")
    if pair is not None:
        if not PAIR_ID_RE.fullmatch(pair):
            raise TrackerNotFoundError("Correlation pair not found")
        matched = next((p for p in pairs if isinstance(p, dict) and p.get("id") == pair), None)
        if matched is None:
            raise TrackerNotFoundError(f"Correlation pair '{pair}' not found")
        return {"snapshotId": snapshot_id, "project": entry["id"], **matched}
    return {
        "snapshotId": snapshot_id,
        "project": entry["id"],
        **payload,
        "pairs": [_strip_pair_observations(p) for p in pairs if isinstance(p, dict)],
    }


def read_regression(
    project_id: str,
    snapshot_id: str,
    years: int | None = None,
    lag: int | None = None,
    model: str | None = None,
    override: Path | str | None = None,
) -> dict[str, Any]:
    manifest = load_manifest(snapshot_id, override=override)
    entry = _project_entry(manifest, project_id)
    is_gold = entry.get("mode") == "gold-legacy"

    if is_gold:
        resolved_model = model or "four-axis"
        if resolved_model == "legacy":
            if years is not None or lag is not None:
                raise TrackerValidationError("legacy regression does not accept years or lag")
            relpath = f"projects/{entry['id']}/regressions/legacy.json"
        elif resolved_model == "four-axis":
            resolved_years = 1 if years is None else years
            resolved_lag = 0 if lag is None else lag
            if resolved_years not in ALLOWED_YEARS:
                raise TrackerValidationError("years must be one of 1, 3, 5, 10")
            if resolved_lag != 0:
                raise TrackerValidationError("gold four-axis regression only supports lag=0")
            relpath = f"projects/{entry['id']}/regressions/four-axis_{resolved_years}_0.json"
        else:
            raise TrackerValidationError("gold supports model=four-axis or model=legacy")
    else:
        resolved_model = model or "project"
        if resolved_model != "project":
            raise TrackerValidationError("generic projects only support model=project")
        resolved_years = 3 if years is None else years
        resolved_lag = 0 if lag is None else lag
        if resolved_years not in ALLOWED_YEARS:
            raise TrackerValidationError("years must be one of 1, 3, 5, 10")
        if resolved_lag not in ALLOWED_LAGS:
            raise TrackerValidationError("lag must be 0 or 1")
        relpath = f"projects/{entry['id']}/regressions/project_{resolved_years}_{resolved_lag}.json"

    path = _artifact_path(snapshot_id, relpath, override=override)
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise TrackerUnavailableError("Regression payload is invalid")
    return {"snapshotId": snapshot_id, "project": entry["id"], "model": resolved_model, **payload}


def read_model_comparison(
    project_id: str,
    snapshot_id: str,
    override: Path | str | None = None,
) -> dict[str, Any]:
    manifest = load_manifest(snapshot_id, override=override)
    entry = _project_entry(manifest, project_id)
    if entry.get("id") != "btc":
        raise TrackerNotFoundError("Model comparison is only available for btc")
    path = _artifact_path(
        snapshot_id, f"projects/{entry['id']}/model_comparison.json", override=override
    )
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise TrackerUnavailableError("Model comparison payload is invalid")
    return {"snapshotId": snapshot_id, "project": entry["id"], **payload}


# ---------------------------------------------------------------------------
# CLI-only build, validation, publish, and rollback helpers
# ---------------------------------------------------------------------------

def build_manifest(
    snapshot_dir: Path,
    *,
    snapshot_id: str,
    default_project: str,
    projects: list[dict[str, Any]],
    published_at: str | None = None,
) -> dict[str, Any]:
    sid = _safe_snapshot_id(snapshot_id)
    files: dict[str, str] = {}
    for file_path in sorted(snapshot_dir.rglob("*")):
        if not file_path.is_file() or file_path.name == "manifest.json":
            continue
        rel = file_path.relative_to(snapshot_dir).as_posix()
        files[rel] = _sha256_file(file_path)
    manifest = {
        "schemaVersion": 1,
        "snapshotId": sid,
        "publishedAt": published_at or datetime.now(UTC).isoformat(),
        "defaultProject": default_project,
        "projects": projects,
        "files": files,
    }
    manifest_path = snapshot_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def validate_snapshot_dir(snapshot_dir: Path) -> dict[str, Any]:
    """Verify manifest integrity, checksums, JSON finiteness, and required project artifacts."""
    manifest_path = snapshot_dir / "manifest.json"
    if not manifest_path.is_file():
        raise TrackerUnavailableError("manifest.json is missing")
    manifest = _read_json(manifest_path)
    if not isinstance(manifest, dict):
        raise TrackerUnavailableError("manifest.json must be a JSON object")
    sid = manifest.get("snapshotId")
    if not isinstance(sid, str) or not SNAPSHOT_ID_RE.fullmatch(sid):
        raise TrackerUnavailableError("manifest.json has invalid snapshotId")
    projects = manifest.get("projects")
    files = manifest.get("files")
    if not isinstance(projects, list) or not projects:
        raise TrackerUnavailableError("manifest.json must declare at least one project")
    if not isinstance(files, dict) or not files:
        raise TrackerUnavailableError("manifest.json must list published files")

    ids = [p.get("id") for p in projects if isinstance(p, dict)]
    if len(ids) != len(projects) or any(not isinstance(i, str) or not PROJECT_ID_RE.fullmatch(i) for i in ids):
        raise TrackerUnavailableError("manifest.json contains invalid project IDs")
    if len(set(ids)) != len(ids):
        raise TrackerUnavailableError("manifest.json contains duplicate project IDs")
    default_project = manifest.get("defaultProject")
    if default_project not in ids:
        raise TrackerUnavailableError("defaultProject must exist in projects")

    for rel, expected in files.items():
        if not isinstance(rel, str) or rel.startswith("/") or ".." in Path(rel).parts:
            raise TrackerUnavailableError(f"Unsafe manifest path: {rel}")
        target = _ensure_within(snapshot_dir, snapshot_dir / rel)
        if not target.is_file():
            raise TrackerUnavailableError(f"Missing snapshot file: {rel}")
        if _sha256_file(target) != expected:
            raise TrackerUnavailableError(f"Checksum mismatch for {rel}")
        if target.suffix == ".json":
            _read_json(target)

    for entry in projects:
        pid = entry["id"]
        required = [
            f"projects/{pid}/project.json",
            f"projects/{pid}/series.json",
            f"projects/{pid}/score_history.json",
            f"projects/{pid}/correlations.json",
        ]
        if entry.get("mode") == "gold-legacy":
            required.extend([
                f"projects/{pid}/history.csv",
                f"projects/{pid}/regressions/legacy.json",
                *(f"projects/{pid}/regressions/four-axis_{y}_0.json" for y in ALLOWED_YEARS),
            ])
        else:
            required.extend(
                f"projects/{pid}/regressions/project_{y}_{lag}.json"
                for y in ALLOWED_YEARS
                for lag in ALLOWED_LAGS
            )
            if pid == "btc":
                required.append(f"projects/{pid}/model_comparison.json")
        for rel in required:
            if rel not in files:
                raise TrackerUnavailableError(f"Missing required artifact: {rel}")
    return manifest


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def publish_snapshot(source_dir: Path, data_dir: Path) -> dict[str, Any]:
    """Validate source_dir, copy into immutable snapshots/{id}, and atomically flip current.json."""
    manifest = validate_snapshot_dir(source_dir)
    sid = manifest["snapshotId"]
    snapshots_dir = data_dir / "snapshots"
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    destination = _ensure_within(snapshots_dir, snapshots_dir / sid)
    if destination.exists():
        raise TrackerUnavailableError(f"Snapshot '{sid}' already exists; snapshots are immutable")

    staging = Path(tempfile.mkdtemp(prefix=f".staging-{sid}-", dir=snapshots_dir))
    try:
        shutil.copytree(source_dir, staging, dirs_exist_ok=True)
        validate_snapshot_dir(staging)
        os.replace(staging, destination)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    pointer = {
        "snapshotId": sid,
        "publishedAt": manifest["publishedAt"],
        "defaultProject": manifest["defaultProject"],
    }
    _atomic_write_json(data_dir / "current.json", pointer)
    return manifest


def rollback_snapshot(snapshot_id: str, data_dir: Path) -> dict[str, Any]:
    """Atomically move current.json back to an existing validated snapshot."""
    target = snapshot_root(data_dir, snapshot_id)
    manifest = validate_snapshot_dir(target)
    pointer = {
        "snapshotId": manifest["snapshotId"],
        "publishedAt": manifest["publishedAt"],
        "defaultProject": manifest["defaultProject"],
    }
    _atomic_write_json(data_dir / "current.json", pointer)
    return manifest
