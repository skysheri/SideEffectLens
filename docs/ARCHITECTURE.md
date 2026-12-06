# Architecture

The core uses only the Python standard library. `model.py` produces canonical snapshots and identifies changed paths; `policy.py` validates a JSON ruleset and evaluates each effect. `runner.py` prepares the disposable fixture, builds a restricted Docker argument vector, handles lifecycle and timeout cleanup, and collects final workspace effects. `report.py` emits JSON and escaped, self-contained HTML. `cli.py` coordinates them and defines stable exit codes.

## Report format

Version 1 run reports include `schema`, `type`, `fixture_fingerprint`, `image`, `status`, `exit_code`, `effects`, and `violations`. Effects contain path, effect kind, and before/after metadata or null. Directory metadata has kind and mode; regular files additionally hold size and SHA-256; symlinks hold a hash of the link target rather than its text.

Comparison reports contain `rows` with path, status (same/new/missing/changed), baseline and candidate effects, exit and lifecycle status, policy violation counts, and a regression flag. Changing the fixture invalidates comparison.

The fixture is copied before execution, and its snapshot is verified against the original. Snapshot traversal does not follow symlinks. Input fixtures containing symlinks or special files are rejected. The Docker run has no host shell fallback. The temporary directory is removed after completion.

## Design decisions

A net-state snapshot is portable and reproducible but cannot establish that every individual operation was recorded. Hashes rather than contents minimize report exposure. Image pulls are explicit and occur outside the command run. Docker stdout/stderr are discarded; failure diagnosis is intentionally limited to exit status. On timeout the named container is forcibly removed or the run fails as an infrastructure error.

Reports are local files rather than a hosted service. Exported HTML has no external assets and escapes untrusted filenames and details.
