<div align="center">
  <img src="docs/banner.svg" alt="SideEffectLens — see what your software changes" width="760">
  
  # SideEffectLens
  
  **Measure the changes software leaves behind.**
  
  [![CI](https://github.com/skysheri/SideEffectLens/actions/workflows/ci.yml/badge.svg)](https://github.com/skysheri/SideEffectLens/actions/workflows/ci.yml)
  ![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)
  ![License](https://img.shields.io/badge/license-MIT-green)
</div>

SideEffectLens measures final filesystem effects of a command in a disposable Docker workspace, checks them against a path policy, and compares the effects of two runs using the same starting fixture. Detect unexpectedly created, changed, or deleted files before a release.

> **Scope:** a developer regression-testing tool, not a malware sandbox, endpoint monitor, system-call tracer, or security certification. Use trusted test commands and images only.

## What it does

- Copies a user-selected test fixture into a fresh temporary workspace; never mounts the original fixture.
- Runs an explicit command without invoking a host shell. Docker networking is disabled; the container root filesystem is read-only, capabilities dropped, and resources constrained.
- Captures deterministic before/after snapshots of workspace paths, types, modes, sizes, and SHA-256 fingerprints.
- Detects created, modified, and deleted paths, including empty directories, link changes, and permission changes.
- Evaluates allow/deny rules, with explicit deny taking precedence.
- Compares runs and highlights new, missing, and changed effects plus exit/status differences.
- Generates standalone, filterable HTML and structured JSON reports. No backend, account, API key, or runtime dependency beyond Python and Docker.

## Quick start

Requirements: Python 3.10+, a **local** Docker Engine or Docker Desktop in Linux/macOS/WSL, and a non-root host user with Docker access. Install and pull the trusted image first:

```sh
git clone https://github.com/skysheri/SideEffectLens.git
cd SideEffectLens
python -m pip install .
docker pull python:3.12-alpine
mkdir -p reports
```

Baseline: a command that only creates the expected output.

```sh
sideeffectlens run --fixture examples/fixture --image python:3.12-alpine \
  --policy examples/policy.json --out reports/baseline.json --html reports/baseline.html \
  -- python -c "from pathlib import Path; Path('result.txt').write_text('ok')"
```

Candidate: a command that also changes the input.

```sh
sideeffectlens run --fixture examples/fixture --image python:3.12-alpine \
  --policy examples/policy.json --out reports/candidate.json --html reports/candidate.html \
  -- python -c "from pathlib import Path; Path('result.txt').write_text('ok'); Path('input.txt').write_text('unexpected')"
```

The second command returns exit 1 because the policy forbids modifying input.txt. The original fixture is unchanged. Compare the reports:

```sh
sideeffectlens compare reports/baseline.json reports/candidate.json \
  --out reports/comparison.json --html reports/comparison.html
```

Open the generated HTML locally in your browser. It includes category filters, path search, and expandable evidence. A [synthetic example](docs/demo-report.html) is also included (download the file and open it locally; it is not a recorded Docker run).

## Policies

```json
{
  "default": "deny",
  "rules": [
    {"action": "allow", "path": "result.txt", "effects": ["created"]},
    {"action": "deny", "path": "input.txt", "effects": ["modified", "deleted"]}
  ]
}
```

Patterns are case-sensitive shell-style globs over slash-separated relative paths. An asterisk can cross directory separators. Rules match each changed path independently, including directories. Explicit deny wins over allow; unmatched effects use the default. Without a policy, all effects are allowed but still reported.

## CLI reference

| Command | Purpose |
|---|---|
| `run --fixture DIR --image IMAGE --out FILE -- COMMAND ...` | Execute in a temporary Docker workspace |
| `compare BASELINE CANDIDATE --out FILE` | Compare two JSON run reports |
| `html REPORT --out FILE` | Render an existing report as HTML |

Optional run flags: `--policy FILE`, `--timeout SECONDS` (1–600, default 30), `--html FILE`. Compare also accepts `--html FILE`. Report output paths must be outside the input fixture; output directories must exist.

Exit codes: **0** success/no violations or regression; **1** command failed, timed out, policy violation, or comparison difference; **2** invalid input, execution infrastructure failure, or report error.

## Design

```mermaid
flowchart LR
 A[Fixture copy] --> B[Before snapshot]
 B --> C[Restricted container]
 C --> D[After snapshot]
 D --> E[Effect diff]
 E --> F[Policy and report]
```

Comparison requires identical fixture fingerprints. It compares paths and full recorded before/after metadata, not just counts. It does not automatically decide whether content changes are acceptable. Use stable inputs and deterministic commands for meaningful tests.

## Privacy and limitations

No automatic uploads or telemetry. Command output and command arguments are not stored in reports. Reports can contain relative filenames, image names, modes, sizes and content hashes; these may be sensitive. Do not include real personal data or secrets in a fixture and review reports before sharing.

Docker reduces exposure but is not a perfect security boundary (especially with a privileged daemon or malicious images). The tool does not trace reads, process launches, temporary changes that are undone before snapshots, network calls, writes to tmpfs, or activity outside /work. It does not compare timestamps, ownership, extended attributes, or ACLs. Snapshot limits are 50,000 entries and 256 MiB of regular files; resource limits do not guarantee a total disk-write quota. Use a dedicated test host and trusted local Docker context. No host execution fallback exists.

## Development

```sh
python -m unittest discover -s tests -v
docker pull python:3.12-alpine
LENS_DOCKER_TEST=1 python -m unittest discover -s tests -p test_docker.py -v
```

Unit tests exercise snapshots, policies, comparisons, CLI behavior, report escaping, Docker argument construction and simulated execution/cleanup. Opt-in integration tests exercise a real local container. CI runs both.

See [architecture](docs/ARCHITECTURE.md), [security](SECURITY.md), and [contribution guidelines](CONTRIBUTING.md).

MIT © 2026 skysheri.

## Screenshot and demo

![SideEffectLens in action](docs/screenshot.png)

[Watch the short demo (MP4)](docs/demo.mp4). The recording uses synthetic example data.

## GitHub Action

Compare two existing run reports produced from identical fixtures. Requires Python 3.10+ on an Ubuntu runner; this action does not run Docker or execute the commands described in reports. The action prints only a generic outcome, not filenames, source comments, scan matches, or report contents. No uploads, credentials, or repository write access are needed. For details, run the CLI locally. The desktop/extension and CLI versions are unchanged; the Action is introduced in the v1.1.0 repository release.

```yaml
name: SideEffectLens check
on: [push, pull_request]
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - uses: skysheri/SideEffectLens@v1.1.0
        with:
          baseline: reports/baseline.json
          candidate: reports/candidate.json
```

Adjust the workspace-relative paths to your repository. Pin to a reviewed commit SHA for production CI. Exit status 0 passes, 1 flags a finding or regression, and 2 indicates invalid inputs or a scan error.
