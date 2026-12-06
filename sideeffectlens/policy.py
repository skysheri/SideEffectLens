"""Allow/deny rules on relative workspace paths. Deny always takes precedence."""
from __future__ import annotations
import fnmatch
import json
from pathlib import Path
from .model import LensError

EFFECTS = {"created", "modified", "deleted"}


def load_policy(path: Path | None) -> dict:
    if path is None:
        return {"default": "allow", "rules": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LensError("Cannot read policy JSON") from exc
    if not isinstance(data, dict) or set(data) - {"default", "rules"}:
        raise LensError("Policy must contain only default and rules")
    if data.get("default") not in {"allow", "deny"} or not isinstance(data.get("rules"), list):
        raise LensError("Policy requires default allow/deny and rules array")
    for rule in data["rules"]:
        if not isinstance(rule, dict) or set(rule) != {"action", "path", "effects"}:
            raise LensError("Rules require action, path and effects")
        p = rule["path"]
        e = rule["effects"]
        if rule["action"] not in {"allow", "deny"} or not isinstance(p, str) or not p or p.startswith("/") or ".." in p.split("/"):
            raise LensError("Invalid policy action or relative pattern")
        if not isinstance(e, list) or not e or not all(isinstance(x, str) and x in EFFECTS for x in e):
            raise LensError("Invalid policy effect list")
    return data


def matches(path: str, pattern: str) -> bool:
    # fnmatchcase operates on the entire slash-separated path; * can cross slashes.
    return fnmatch.fnmatchcase(path, pattern)


def violations(changes: list[dict], policy: dict) -> list[dict]:
    bad = []
    for change in changes:
        applicable = [r for r in policy["rules"]
                      if change["effect"] in r["effects"] and matches(change["path"], r["path"])]
        blocked = any(r["action"] == "deny" for r in applicable)
        allowed = any(r["action"] == "allow" for r in applicable)
        if blocked or (not allowed and policy["default"] == "deny"):
            bad.append({"path": change["path"], "effect": change["effect"],
                        "reason": "explicit deny" if blocked else "no allow rule"})
    return bad
