# Security model

Use only trusted test commands and trusted local container images. Do not use SideEffectLens for malware analysis, production data, or as a replacement for a dedicated sandbox. Docker access can grant powerful host privileges.

The command runs with networking disabled, read-only root filesystem, no added capabilities, no-new-privileges, a non-root UID/GID, and resource limits. Only the disposable fixture copy is explicitly bind-mounted, and no host credentials or host environment variables are passed as command environment variables. The image itself is trusted and may define environment variables. Commands can still access their container environment and write to the mounted copy and temporary filesystem.

Report paths and hashes can be sensitive. The project does not send reports anywhere; do not commit real fixtures or results. Never pass credentials as command arguments.

Report suspected vulnerabilities through the repository's security reporting or a minimal issue without secrets or exploit details. Do not include actual credentials or private files.
