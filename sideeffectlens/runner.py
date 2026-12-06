"""Run trusted test commands inside restricted, disposable Docker containers."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from .model import LensError, SCHEMA_VERSION, effects, snapshot
from .policy import violations


def fingerprint(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def docker_args(image: str, work: Path, command: list[str], name: str) -> list[str]:
    if not image or image.startswith("-") or any(c.isspace() for c in image):
        raise LensError("Invalid Docker image reference")
    if not command or not command[0]:
        raise LensError("A command is required after --")
    if "," in str(work):
        raise LensError("Temporary workspace path cannot contain commas")
    if not hasattr(os, "getuid") or not hasattr(os, "getgid"):
        raise LensError("Docker runs require Linux/macOS or WSL")
    if os.getuid() == 0:
        raise LensError("Run SideEffectLens as a non-root host user")
    return ["docker", "run", "--rm", "--name", name, "--pull=never",
            "--network=none", "--read-only", "--cap-drop=ALL", "--log-driver=none",
            "--security-opt=no-new-privileges=true", "--pids-limit=128",
            "--memory=512m", "--cpus=1", "--ulimit", "fsize=67108864:67108864",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m",
            "--env", "HOME=/tmp", "--workdir", "/work",
            "--mount", f"type=bind,src={work},dst=/work",
            "--entrypoint", command[0], image, *command[1:]]


def run(fixture: Path, image: str, command: list[str], policy: dict,
        timeout: int = 30) -> dict:
    if not 1 <= timeout <= 600:
        raise LensError("Timeout must be between 1 and 600 seconds")
    if shutil.which("docker") is None:
        raise LensError("Docker is required; no unsafe host-execution fallback exists")
    if fixture.is_symlink() or not fixture.is_dir():
        raise LensError("Fixture must be a real directory")
    original = snapshot(fixture)
    if any(x["kind"] not in {"file", "directory"} for x in original.values()):
        raise LensError("Fixtures may contain only regular files and directories")
    with tempfile.TemporaryDirectory(prefix="sideeffectlens-") as tmp:
        work = Path(tmp) / "work"
        shutil.copytree(fixture, work, symlinks=True)
        before = snapshot(work)
        if before != original:
            raise LensError("Fixture changed during copy")
        name = "sideeffectlens-" + uuid.uuid4().hex
        args = docker_args(image, work, command, name)
        code = None
        status = "finished"
        # Output is deliberately discarded: it may contain secrets, and can be unbounded.
        try:
            process = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, timeout=timeout, check=False)
            code = process.returncode
            if code == 125:
                raise LensError("Docker failed to start or execute; ensure image is present and daemon is available")
        except subprocess.TimeoutExpired:
            status = "timeout"
        except OSError as exc:
            raise LensError("Unable to start Docker") from exc
        finally:
            # On timeout the client may die while the container survives.
            try:
                cleanup = subprocess.run(["docker", "rm", "-f", name], stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         timeout=15, check=False)
                if status == "timeout" and cleanup.returncode != 0:
                    raise LensError("Timed-out container cleanup could not be confirmed")
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise LensError("Container cleanup could not be confirmed") from exc
        after = snapshot(work)
        changes = effects(before, after)
        return {"schema": SCHEMA_VERSION, "type": "run", "fixture_fingerprint": fingerprint(before),
                "image": image, "status": status, "exit_code": code,
                "effects": changes, "violations": violations(changes, policy)}
