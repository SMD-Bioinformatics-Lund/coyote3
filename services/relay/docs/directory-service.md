# Watch a directory for sample ingestion

Run one `coyote-relay-watch` service where the sample files are readable. The Coyote4 API and ingestion worker can run elsewhere, including in Docker. The watcher needs a mounted input directory, private writable state, and an API bearer token. All database writes happen in the Coyote4 installation.

1. Relay scans the directory and its subdirectories every 30 seconds by default. It selects filenames ending in `coyote4.yaml`.
2. It reads each eligible YAML and streams its declared analysis files into a temporary ZIP. Relative paths start at the YAML's directory. BAM and BAI paths in specimen metadata remain references.
3. It uploads the YAML and ZIP to the asynchronous sample endpoint and saves the returned job ID. The server worker validates and imports the sample. Relay checks accepted jobs on subsequent scans while continuing to discover other manifests.
4. A successful job with a sample ID changes `sample.coyote4.yaml` to `sample.coyote4.yaml.done`. A terminal failure changes it to `sample.coyote4.yaml.failed`. Previous markers at that name are preserved in a sibling history directory.

Place the data files first and publish the completed YAML last, using a rename from a temporary filename. Keep the published files immutable until acknowledged. Use one watcher and one persistent state directory per input tree. Leave the server's beat directory scanner (`COYOTE4_INGEST_WATCH_ENABLED`) disabled for the same tree. The server ingestion **worker** still needs to be running.

## Credentials and paths

Create a managed service token with the operations **sample_upload_async** and **job_status**, scoped to the required assays and environments. Store it in a file readable only by the service account. Configure the published Coyote4 application URL, including its deployment prefix. For a private certificate authority, use `--ca-bundle` or `COYOTE_RELAY_CA_BUNDLE`. Use the same token identity for submission and status checks.

Use `--input-root` for additional trusted directories containing declared files. Repeat it for each directory and mount those directories when running in a container. Relay reads regular files and rejects symlinks. Keep credentials and state outside all input roots. The state directory must be owned by the service account and have mode `0700`. Allow room there for one temporary sample archive at a time.

## Run directly on Linux

Install the matching Core and Relay wheels using Python 3.12 or later and have `curl` available. From a Coyote4 checkout, `make wheel-core wheel-relay` produces both wheels in `dist/wheels/`. On an independent host, copy the two release wheels into a local `wheels/` directory and run:

```bash
python3 -m venv "$HOME/.local/share/coyote-relay/venv"
"$HOME/.local/share/coyote-relay/venv/bin/python" -m pip install \
  wheels/coyote_core-4.0.0-py3-none-any.whl \
  wheels/coyote_relay-1.0.0-py3-none-any.whl
```

With a writable source directory, the service account renames the YAML locally:

```bash
"$HOME/.local/share/coyote-relay/venv/bin/coyote-relay-watch" \
  --directory /srv/coyote/incoming \
  --state-dir "$HOME/.local/state/coyote-relay" \
  --base-url https://coyote.example.org/coyote4_stage \
  --token-file "$HOME/.config/coyote-relay/token"
```

With a read-only mount, append the following options to that command. Relay still discovers and reads everything from the mount. SSH is used only to acknowledge the original YAML after a terminal result:

```text
--remote relay@files.example.org
--remote-root /data/coyote/incoming
--identity-file /etc/coyote-relay/marker_ed25519
--known-hosts-file /etc/coyote-relay/known_hosts
```

For example, local `/srv/coyote/incoming/run1/sample.coyote4.yaml` maps to remote `/data/coyote/incoming/run1/sample.coyote4.yaml`. The same relative path must identify the same file. Absolute manifest input paths beneath the remote root also resolve through the local mount. When both hosts use the same path, omit `--remote-root`.

The SSH account needs directory traversal, permission to read the YAML for its hash, and permission to rename it in its parent directory. Use a dedicated account with access limited to the input tree and a verified host key. The remote acknowledgement uses a POSIX shell and GNU coreutils. `--identity-file` is optional when the service account has suitable OpenSSH authentication. `--ssh-port` selects a nonstandard port. Pending jobs, changed YAMLs and unreachable SSH hosts retain their receipts.

## Run as a native systemd user service

Install the wheels in the virtual environment above. Put the API token at `~/.config/coyote-relay/token` and create `~/.config/coyote-relay/watch.env` under the service account. For example:

```ini
RELAY_WATCH_DIRECTORY=/srv/coyote/incoming
COYOTE_RELAY_API_URL=https://coyote.example.org/coyote4_stage
```

For SSH acknowledgements, add the following settings, using paths readable by that account:

```ini
COYOTE_RELAY_WATCH_REMOTE=relay@files.example.org
COYOTE_RELAY_WATCH_REMOTE_ROOT=/data/coyote/incoming
COYOTE_RELAY_WATCH_IDENTITY_FILE=/etc/coyote-relay/marker_ed25519
COYOTE_RELAY_WATCH_KNOWN_HOSTS_FILE=/etc/coyote-relay/known_hosts
```

Install the unit supplied in the Relay wheel and start it:

```bash
install -d -m 700 "$HOME/.config/systemd/user"
install -m 644 "$("$HOME/.local/share/coyote-relay/venv/bin/python" -c \
  'from importlib.resources import files; print(files("coyote_relay") / "assets/coyote-relay-watch.service")')" \
  "$HOME/.config/systemd/user/coyote-relay-watch.service"
systemctl --user daemon-reload
systemctl --user enable --now coyote-relay-watch
journalctl --user -u coyote-relay-watch -f
```

For unattended operation across logout and reboot, the host administrator must enable the service account's systemd user manager at boot. To change the input glob, add data mounts, or tune the scan interval in a native deployment, set the corresponding command options in a unit override.

## Run as a Docker service

The optional Compose service uses the same watcher and the base Core and Relay wheels. For an existing Coyote4 Compose installation, add these values to its selected environment file. Set the numeric user and group IDs to those of the non-root file-reading account. Create the host state directory as that account with mode `0700`.

```ini
RELAY_WATCH_UID=10001
RELAY_WATCH_GID=10001
RELAY_WATCH_DIRECTORY=/srv/coyote/incoming
RELAY_WATCH_STATE=/srv/coyote/relay-state
RELAY_WATCH_CREDENTIALS=/etc/coyote-relay
COYOTE_RELAY_API_URL=https://coyote.example.org/coyote4_stage
RELAY_WATCH_ACCESS=ro
COYOTE_RELAY_WATCH_REMOTE=relay@files.example.org
COYOTE_RELAY_WATCH_REMOTE_ROOT=/data/coyote/incoming
COYOTE_RELAY_WATCH_IDENTITY_FILE=/run/relay-credentials/marker_ed25519
COYOTE_RELAY_WATCH_KNOWN_HOSTS_FILE=/run/relay-credentials/known_hosts
```

Place the token in `/etc/coyote-relay/token` on the host. Mount only the credentials required by this service. For local renaming, set `RELAY_WATCH_ACCESS=rw` and omit the four SSH settings. Compose mounts the input tree at the same absolute path inside the container. Relative manifest paths and absolute paths under that tree both work.

Build current wheels from the checkout, then start the watcher using the same project and environment file as the application:

```bash
make wheel-core wheel-relay
./install.sh compose --mode docker --environment stage --project coyote4_stage \
  --env-file .smd_configs/staging-v4.env \
  --overlay deploy/compose/docker-compose.relay-watch.yml \
  up -d --build --no-deps relay-watch
```

To run the container independently on another Docker host, distribute the built image through your normal image distribution process. The host needs access to the published HTTPS endpoint. This example uses a writable mount and a previously built image:

```bash
docker run -d --name coyote-relay-watch --restart unless-stopped \
  --mount type=bind,src=/srv/coyote/incoming,dst=/srv/coyote/incoming \
  --mount type=bind,src=/srv/coyote/relay-state,dst=/var/lib/coyote-relay \
  --mount type=bind,src=/etc/coyote-relay,dst=/run/relay-credentials,readonly \
  -e COYOTE_RELAY_API_URL=https://coyote.example.org/coyote4_stage \
  coyote4-relay-watch:4.0.0-stage \
  --directory /srv/coyote/incoming --state-dir /var/lib/coyote-relay \
  --token-file /run/relay-credentials/token
```

For SSH acknowledgement, make the first mount read-only and append the SSH options from the native example using the credential paths **inside** the container. `127.0.0.1` inside the watcher points to that container. Use the published application URL reachable from the Docker network.

## Recovery

Service logs identify a manifest by a hash of its path. The corresponding `<hash>.json` in the private state directory records its progress. A private `<hash>.error.json` contains the last outstanding diagnostic and source path. These files can contain sample information. Preserve them across restarts.

| What happened | What the watcher does |
| --- | --- |
| A declared input is missing or temporarily unreadable | Leaves the YAML in place and tries to package it on a later scan. |
| The API could not be contacted before transmission, rejected credentials, or rate-limited the request | Tries again. Restore connectivity or the scoped credential. |
| An accepted job is still running, or its status is unavailable | Polls the saved job ID. |
| SSH or local marking failed after a terminal result | Retries the marker operation using the saved outcome. The upload is already finished. |
| The upload may have reached the API, but the client has no job ID | Keeps a `pending` receipt and holds the YAML. Reconcile it against the server's ingestion jobs and audit records before any resubmission. |
| An accepted manifest was edited | Holds the manifest for reconciliation and continues with other files. |

Only archive a pending receipt for a fresh attempt after establishing that the original upload created no job and committed no sample. If a job exists, use its recorded outcome to reconcile the marker. `--interval` sets seconds between scans and `--timeout` sets the HTTP upload deadline. Stop the foreground watcher with Ctrl+C or stop its service through the process manager.
