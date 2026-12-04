#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail

if [[ $# != 2 ]]; then
    echo "Usage: bash scripts/quality/check_password_rollback.sh WRITER_IMAGE ROLLBACK_IMAGE" >&2
    exit 2
fi

writer=$(docker image inspect --format '{{.Id}}' -- "$1")
reader=$(docker image inspect --format '{{.Id}}' -- "$2")
isolated=(--rm --pull never --network none --read-only --cap-drop ALL
    --security-opt no-new-privileges --tmpfs "/tmp:size=32m,mode=1777"
    --entrypoint python -e ENV_NAME=test)

# Only the synthetic verifier crosses the pipe. Both processes run the installed application.
docker run "${isolated[@]}" -e AUTH_PASSWORD_SCHEME=argon2id \
    -e AUTH_ARGON2_MEMORY_KIB="${AUTH_ARGON2_MEMORY_KIB:-65536}" "$writer" -c '
from coyote_api.security.passwords import hash_password
verifier = hash_password("synthetic rollback check")
if not verifier.startswith("$argon2id$"):
    raise SystemExit("Candidate did not write an Argon2id verifier")
print(verifier)
' | docker run -i "${isolated[@]}" -e AUTH_PASSWORD_SCHEME=scrypt "$reader" -c '
import sys
from coyote_api.security.models import UserModel
verifier = sys.stdin.read().strip()
if not verifier or not UserModel.validate_login(verifier, "synthetic rollback check"):
    raise SystemExit("Rollback image cannot verify the candidate credential format")
if UserModel.validate_login(verifier, "incorrect synthetic input"):
    raise SystemExit("Rollback image accepted an incorrect password")
'
printf 'Argon2id rollback verified. Writer %s  Reader %s\n' "$writer" "$reader"
