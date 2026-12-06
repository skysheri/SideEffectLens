"""Deterministic snapshots and effect comparison; no file contents in reports."""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path
from typing import Any

MAX_ENTRIES = 50_000
MAX_BYTES = 256 * 1024 * 1024
SCHEMA_VERSION = 1


class LensError(Exception):
    """A predictable, actionable error."""


def snapshot(root: Path, *, max_entries: int = MAX_ENTRIES,
             max_bytes: int = MAX_BYTES) -> dict[str, dict[str, Any]]:
    if root.is_symlink() or not root.is_dir():
        raise LensError("Snapshot root must be a real directory")
    result: dict[str, dict[str, Any]] = {}
    total = 0

    def visit(directory: Path) -> None:
        nonlocal total
        with os.scandir(directory) as it:
            entries = sorted(it, key=lambda ent: ent.name)
        for ent in entries:
            if len(result) >= max_entries:
                raise LensError("Snapshot entry limit exceeded")
            path = Path(ent.path)
            rel = path.relative_to(root).as_posix()
            info = ent.stat(follow_symlinks=False)
            mode = stat.S_IMODE(info.st_mode)
            item: dict[str, Any] = {"mode": mode}
            if stat.S_ISLNK(info.st_mode):
                # Do not follow or expose link targets.
                target = os.readlink(path)
                item.update(kind="symlink", sha256=hashlib.sha256(os.fsencode(target)).hexdigest())
            elif stat.S_ISDIR(info.st_mode):
                item.update(kind="directory")
            elif stat.S_ISREG(info.st_mode):
                total += info.st_size
                if total > max_bytes:
                    raise LensError("Snapshot byte limit exceeded")
                digest = hashlib.sha256()
                flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                with os.fdopen(os.open(path, flags), "rb") as stream:
                    actual = os.fstat(stream.fileno())
                    if not stat.S_ISREG(actual.st_mode) or (actual.st_dev, actual.st_ino) != (info.st_dev, info.st_ino):
                        raise LensError("File changed during snapshot")
                    remaining = info.st_size
                    while remaining:
                        chunk = stream.read(min(remaining, 65536))
                        if not chunk:
                            raise LensError("File changed during snapshot")
                        digest.update(chunk)
                        remaining -= len(chunk)
                    if stream.read(1):
                        raise LensError("File changed during snapshot")
                    end = os.fstat(stream.fileno())
                    if (end.st_size, end.st_mtime_ns) != (info.st_size, info.st_mtime_ns):
                        raise LensError("File changed during snapshot")
                item.update(kind="file", size=info.st_size, sha256=digest.hexdigest())
            else:
                item.update(kind="special")
            result[rel] = item
            if item["kind"] == "directory":
                visit(path)

    try:
        visit(root)
    except OSError as exc:
        raise LensError(f"Cannot snapshot workspace: {exc.strerror}") from exc
    return result


def effects(before: dict, after: dict) -> list[dict]:
    changes = []
    for path in sorted(before.keys() | after.keys()):
        old, new = before.get(path), after.get(path)
        if old == new:
            continue
        kind = "created" if old is None else "deleted" if new is None else "modified"
        changes.append({"path": path, "effect": kind, "before": old, "after": new})
    return changes


def compare_reports(baseline: dict, candidate: dict) -> dict:
    if baseline.get("schema") != SCHEMA_VERSION or candidate.get("schema") != SCHEMA_VERSION:
        raise LensError("Unsupported run report schema")
    if baseline.get("type") != "run" or candidate.get("type") != "run":
        raise LensError("Comparison requires two run reports")
    if baseline.get("fixture_fingerprint") != candidate.get("fixture_fingerprint"):
        raise LensError("Initial fixtures differ; comparison would be misleading")
    a = {x["path"]: x for x in baseline["effects"]}
    b = {x["path"]: x for x in candidate["effects"]}
    rows = []
    for path in sorted(a.keys() | b.keys()):
        old, new = a.get(path), b.get(path)
        status = "same" if old == new else "new" if old is None else "missing" if new is None else "changed"
        rows.append({"path": path, "status": status, "baseline": old, "candidate": new})
    return {"schema": SCHEMA_VERSION, "type": "comparison", "rows": rows,
            "baseline_exit": baseline["exit_code"], "candidate_exit": candidate["exit_code"],
            "baseline_status": baseline["status"], "candidate_status": candidate["status"],
            "baseline_policy_violations": len(baseline["violations"]),
            "candidate_policy_violations": len(candidate["violations"]),
            "regression": any(r["status"] != "same" for r in rows)
            or baseline["exit_code"] != candidate["exit_code"]
            or baseline["status"] != candidate["status"]
            or len(candidate["violations"]) > 0}
