# Changelog

## v1.0.0

- The installer distinguishes planning from apply failures and gives recovery steps
  for checking the isolated demo state before repeating an installation.

- Package synthetic configuration, DNA/RNA manifests and demonstration assets independently.
- Provide explicit installation commands and optional authenticated API routes.
- Require isolated demo database names, endpoints and credentials before installation.
- Preserve reviewed samples, resource collision checks and normal transactional ingestion,
  including explicit audit ownership for transcript writes during installation.
