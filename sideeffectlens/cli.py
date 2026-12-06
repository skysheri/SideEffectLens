"""Command line interface and stable exit codes."""
from __future__ import annotations
import argparse
import sys
from pathlib import Path
from . import __version__
from .model import LensError, compare_reports
from .policy import load_policy
from .runner import run
from .report import read_report, write_html, write_json


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sideeffectlens", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="mode", required=True)
    r = sub.add_parser("run", help="Run a command in a disposable Docker workspace")
    r.add_argument("--fixture", type=Path, required=True)
    r.add_argument("--image", required=True)
    r.add_argument("--policy", type=Path)
    r.add_argument("--timeout", type=int, default=30)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--html", type=Path)
    r.add_argument("command", nargs=argparse.REMAINDER)
    c = sub.add_parser("compare", help="Compare two run reports from identical fixtures")
    c.add_argument("baseline", type=Path)
    c.add_argument("candidate", type=Path)
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--html", type=Path)
    h = sub.add_parser("html", help="Render existing JSON report as standalone HTML")
    h.add_argument("report", type=Path)
    h.add_argument("--out", type=Path, required=True)
    a = parser.parse_args(argv)
    try:
        if a.mode == "html":
            write_html(a.out, read_report(a.report))
            return 0
        if a.html and a.out.resolve() == a.html.resolve():
            raise LensError("JSON and HTML output paths must differ")
        if a.mode == "run":
            command = a.command[1:] if a.command and a.command[0] == "--" else a.command
            if not command:
                raise LensError("Specify the command after --")
            if any(x.resolve().is_relative_to(a.fixture.resolve()) for x in (a.out, a.html) if x):
                raise LensError("Reports must be outside the input fixture")
            result = run(a.fixture, a.image, command, load_policy(a.policy), a.timeout)
            failed = result["status"] != "finished" or result["exit_code"] != 0 or bool(result["violations"])
            print(f'{len(result["effects"])} effects; {len(result["violations"])} violations; {result["status"]}')
        else:
            result = compare_reports(read_report(a.baseline), read_report(a.candidate))
            failed = result["regression"]
            print(f'{len(result["rows"])} compared paths; regression={failed}')
        write_json(a.out, result)
        if a.html:
            write_html(a.html, result)
        return 1 if failed else 0
    except (LensError, OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
        print(f"sideeffectlens: {exc}", file=sys.stderr)
        return 2
