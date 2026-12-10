# Email and notifications

## Delivery channels

| Event | Email | In-app behavior |
| --- | --- | --- |
| Local account invitation | Account setup link | Administrative workflow feedback |
| Local password reset | Reset link to the saved account email | Security notification to administrators |
| LDAP or local recovery without email | Queued notice to system administrators and superusers | Pending request in **Admin → Users → Password recovery** |
| Assisted recovery completed | Queued completion notice to the account owner, if an email is saved | Completion notification to the account owner |
| Password set or changed | Confirmation | Workflow feedback |
| Profile or account-status change | Account notification | Workflow feedback |
| Administrative broadcast | Generic notice linking to the inbox, when configured | Durable recipient-scoped message |
| Clinical-rule or catalog approval request/outcome | Not currently emailed | Durable workflow notification with a target link |
| System errors and missing expected ingest files | Independent monitor sends diagnostic excerpts to the configured role | Separate from application email and clinical inbox visibility |

Authentication and account email uses the shared SMTP helper. Broadcast email is
delivered by Celery, not during the HTTP request. Its subject and body do not copy
broadcast text or clinical information; recipients must sign in to read the message.

All messages include an HTML alternative and plain text, the embedded Coyote4
logo, a severity badge, and an automated-message footer. No remote image request
is needed to display the logo. Non-production emails show the environment.
Supported severity labels are **INFO**, **IMPORTANT**, **WARNING**, **CRITICAL**,
and **SUCCESS**. Account-security messages use IMPORTANT; broadcast severity is
selected by the sender.

## Inbox and unread count

The bell loads the newest 200 authorized messages. The notification center retrieves an older page when selected. The live feed signals changes, and focus and periodic refreshes recheck access. Each request applies current sample permissions, expiry, withdrawal and per-user dismissals. A sample-linked message disappears when the sample is deleted or access is revoked.

The inbox response reports `unread_count` for the returned page. A client requesting `include_unread_total=true` also receives `unread_total` across all accessible messages. An older API supplies the page-local count only, so the browser uses its history-reading compatibility path during a rolling upgrade.

## Account recovery

Users enter their **username** on **Forgot password**. Automatic selection uses
local authentication first when an account supports both local and LDAP; users
can explicitly select LDAP. The public response does not disclose whether an
account exists, is disabled, or has a saved email address.

For local accounts with a saved email, Coyote sends its existing expiring,
single-use reset link. No email address supplied by the requester is used.
LDAP accounts and local accounts without email create a persisted assisted
request. Repeated submissions reuse the pending request and notification.

System administrators and superusers receive an inbox message and queued email.
In **Admin → Users → Password recovery**, verify the requester using your center's
identity verification procedure. For LDAP, perform the reset through the external
directory service and deliver credentials through its approved channel. Coyote
never generates, stores or emails LDAP passwords. For local accounts without
email, associate a verified email in account administration and use the local
reset flow. Select **Mark completed** only after recovery is actually completed.
The request records the completing administrator and time, audit records retain
the event, and the owner receives a completion notice. Retrying completion keeps
the original administrator and time. Disabled accounts or changed providers must
be reviewed before a request can be completed. The panel lists up to 200 pending
requests, oldest first; refreshing after completion loads the next requests.

Recovery notification emails use the same durable delivery queue as broadcasts,
with the security sender. SMTP, the maintenance worker and scheduler must be
configured and running. These emails include recovery instructions or completion
confirmation but no passwords or reset tokens. Missing email prevents email
delivery; the in-app notification remains available. Delivery failure does not
change the public recovery acknowledgement. Check logs and the notification
outbox when investigating delivery, and retry a request or completion if its
notification could not be persisted.

## Configuration

Configure the API and worker consistently with `SMTP_HOST`, `SMTP_PORT`,
`SMTP_FROM_EMAIL`, `SMTP_FROM_NAME`, `SMTP_USERNAME`, `SMTP_PASSWORD`,
`SMTP_USE_TLS`, and `SMTP_USE_SSL`. STARTTLS and implicit TLS are alternative
transport modes; use the one required by the relay. TLS certificates are verified.
`PUBLIC_BASE_URL` and `SCRIPT_NAME` must identify the externally reachable
application URL, including any deployment prefix.

| Setting | Development default | Purpose |
| --- | --- | --- |
| `SMTP_FROM_EMAIL` | `no-reply@coyote4.local` | Invitations and general account messages |
| `SMTP_SECURITY_FROM_EMAIL` | `security@coyote4.local` | Password and account-change notifications |
| `SMTP_INFO_FROM_EMAIL` | `info@coyote4.local` | Administrative broadcasts |

These mailboxes are unmonitored. Coyote4 sets automated-message headers and a
Reply-To address matching the sender, but cannot disable an email client's Reply
button or reject incoming mail itself. Configure inbound rejection or an appropriate
unmonitored-mailbox response on the mail server. Do not silently discard security
reports sent to an address users have been told is monitored.

Use relay-authorized addresses on a center-owned domain in production. The
`.local` suffix is [reserved for local name resolution](https://www.rfc-editor.org/rfc/rfc6762.html),
not a public mail domain. Authorize all three senders with the relay and configure
the center's SPF, DKIM, and DMARC policy as appropriate.

The maintenance worker and Celery beat must be running for broadcast email. Beat requests
delivery every 30 seconds; each execution processes up to ten recipients. The
broadcast response reports `email_state: pending` when email was queued, or
`not_configured` when SMTP or the public URL was unavailable. Neither status
proves delivery. Enabling SMTP does not email previously unqueued broadcasts.

Install declared MongoDB indexes before starting an updated API or worker. With
the target deployment environment loaded, run:

```bash
PYTHONPATH=. .venv/bin/python scripts/database/manage_mongo_indexes.py apply
```

The notification repository declares `email_deliveries_state` for queued delivery
lookup, alongside its existing recipient and expiry indexes.

Recipient state lives in `notifications.email_deliveries`. A worker atomically
claims a two-minute lease, rechecks the account's active state and email address,
and records `sent`, `failed`, or `skipped`. Expired leases can be reclaimed; after
three interrupted attempts the record becomes `unknown` for operator review.
Terminal failures are not automatically retried. SMTP acceptance and MongoDB
updates cannot form one transaction: a worker crash after acceptance can produce
a duplicate on retry. Inspect uncertain outcomes before manually resending.

## Broadcast lifecycle

The admin broadcast composer accepts Markdown using the same renderer as analysis
comments. Its Write and Preview modes support reviewing formatting before sending.
Raw HTML is escaped; links use the renderer's supported HTTP(S) syntax. Stored
message text remains Markdown, not pre-rendered HTML.

The tray shows a title and severity badge. Expanding a message reveals its body and
marks it read. **Mark as unread** reverses the recipient's read state. Reading never
withdraws a broadcast. Removing one message or clearing the inbox saves a
recipient-specific dismissal in MongoDB. It survives login, browser changes and
redeployment; the message remains stored and visible to other recipients.
The UI removes server messages only after the dismissal request succeeds.
Only its sender can withdraw a broadcast for everyone.
The sender can review and withdraw messages under **Sent broadcasts**, even when
the sender was not a recipient. Withdrawal records the sender and timestamp and
emits `notification.broadcast.withdrawn` in the audit log.

An optional expiry is entered in the sender's local time and submitted as a
timezone-aware timestamp. Past or timezone-less values are rejected. Without an
expiry, a broadcast remains visible until the recipient dismisses it or its sender
withdraws it. With a connected browser and MongoDB change streams available, a
withdrawal triggers an immediate inbox refresh. The API starts its activity watchers
at startup. The browser also refreshes on focus and every 30 seconds to recover
missed events and remove expired notices. Withdrawal and expiry stop new email claims.
Already accepted or in-flight SMTP delivery cannot be recalled.

| Recipient operation | API |
| --- | --- |
| Read the inbox, including read messages | `GET /api/v1/notifications?limit=200&offset=0`; increment offset for older pages |
| Subscribe to inbox changes | `GET /api/v1/notifications/events` (server-sent events) |
| Mark one message read | `PATCH /api/v1/notifications/{id}/read` |
| Mark one message unread | `PATCH /api/v1/notifications/{id}/unread` |
| Mark all visible server messages read | `PATCH /api/v1/notifications/read-all` |
| Remove one message from your inbox | `PATCH /api/v1/notifications/{id}/dismiss` |
| Clear your inbox, including broadcasts | `DELETE /api/v1/notifications` |

The header bell previews the five newest notifications. Opening the preview preserves
their read state. Choose **Open notification center** to read a full message or manage the inbox.

An authenticated browser subscribes to inbox changes and fetches the current recipient's
messages when signaled. The stream carries no message text or identifiers. Reconnecting
refreshes the inbox, and the browser also reconciles periodically and on window focus.
Email follows its separate delivery schedule.

All recipient endpoints use the authenticated account. Requests cannot select
another account's read state. Shared activity audiences are described in
[audit and notifications](audit-and-logging.md#shared-activity-and-reported-samples).

| Stored field | Purpose |
| --- | --- |
| `is_broadcast` | Enforces sender-only withdrawal for all recipients; personal dismissal remains available |
| `severity` | Semantic importance, independent of message category |
| `message` | Original Markdown body |
| `created_by`, `recipients` | Sender identity and recipient snapshot |
| `expires_on` | Optional visibility deadline; not a deletion timestamp |
| `withdrawn_on`, `withdrawn_by` | Sender-controlled withdrawal history |
| `read_by`, `dismissed_by` | Durable per-recipient read and dismissal state |
| `email_deliveries` | Per-recipient SMTP delivery state |

Notification records are retained in MongoDB after expiry or withdrawal. They are
not removed by TTL or application cleanup. Plan storage retention and backups
accordingly. `NOTIFICATION_RETENTION_DAYS` supplies the visibility duration for
non-broadcast workflow messages; it does not expire new broadcasts. Personal
messages can still be cleared by their recipient without affecting anyone else.

Redeployment skips existing installation data unless an operator requests forced
maintenance. Notification delivery uses stable event identities and insert-only
writes, so replaying an old event does not reset read or dismissal state. Actual
new publications, including forced reference replacements, can generate new messages.
Browser-only notices are not server records and remain scoped to the current session.

## Local testing without an SMTP relay

[Mailpit](https://mailpit.axllent.org/docs/install/docker/) captures test messages
without forwarding them. Its SMTP port is 1025 and browser interface is 8025.
Use synthetic accounts and messages only.

Add the optional Compose override to the same deployment command and environment
file used for the application:

```bash
./install.sh compose --env-file .coyote4_dev_env \
  -f deploy/compose/docker-compose.yml \
  -f deploy/compose/docker-compose.dev.yml \
  -f deploy/compose/docker-compose.mail.yml --profile mail up -d mailpit
```

For API and workers inside that Compose network, use:

```dotenv
SMTP_HOST=mailpit
SMTP_PORT=1025
SMTP_USE_TLS=0
SMTP_USE_SSL=0
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM_EMAIL=coyote4@example.test
SMTP_INFO_FROM_EMAIL=info@example.test
SMTP_SECURITY_FROM_EMAIL=security@example.test
SMTP_FROM_NAME=Coyote4
```

For a host-run API, use `SMTP_HOST=127.0.0.1`. Recreate the API and worker with
the test settings, then open `http://127.0.0.1:8025`. Trigger an invitation or reset
for a synthetic account. Publish a broadcast to that account and check both the
in-app message and captured email, including the deployment prefix in the link.
The optional service binds published ports to loopback and configures no relay.
Do not use this capture service for production or real clinical messages.

Before production acceptance, separately verify connectivity from API and worker
containers, relay credentials and TLS, sender authorization, delivered messages,
and working links. A local capture test cannot establish production delivery.

## Automated checks

SMTP unit tests simulate acceptance and failures without delivering email. MongoDB
lease tests use a UUID-named disposable database and a mocked SMTP sender:

```bash
NOTIFICATION_TEST_MONGO_URI='mongodb://127.0.0.1:27017/?replicaSet=coyote4-rs' \
  .venv/bin/pytest -q --no-cov tests/integration/test_notification_email_delivery.py
```

The tests remove only their temporary database. They do not read deployment users
or messages. Keep credentials out of command history; provide a protected environment
variable when authentication is required.

## Runtime email switch

In **Admin → Application Controls → Email Service**, use **Outgoing email**
to enable or disable application email, then save controls. The stored setting
is `email.enabled` and defaults to true for existing installations.

Disabling it prevents subsequent account, password-reset, security, and broadcast
email delivery. In-app notifications and audits continue. Queued broadcast email
waits until delivery is enabled again; disabling the switch cannot recall an
SMTP operation already underway. SMTP configuration is still required when the
switch is enabled. No container restart is required after saving this control.

The independent `monitor` does not read this database switch. It loads SMTP settings
and `ERROR_EMAIL_GROUP` at startup. When a disk-log email is due, it resolves the
current active recipients in that role, including on retries. Changing the application
email switch does not pause system-error mail.

| Channel | Effective control | Pending/in-flight behavior |
| --- | --- | --- |
| Account, password and security email | Application `email.enabled` and runtime SMTP settings | Subsequent sends are disabled; accepted mail cannot be recalled. |
| Broadcast email | Application switch, SMTP/public URL configuration, maintenance worker and beat | Queued recipients wait while application delivery is disabled. |
| In-app workflow and broadcast messages | Authenticated audiences, current clinical access, expiry and withdrawal | Continue when SMTP is disabled; access checks still apply. |
| System-error mail | Monitor process, startup SMTP settings and `ERROR_EMAIL_GROUP` recipients | Independent disk queue; accepted mail cannot be recalled. |

To pause system-error mail immediately, use the deployment's existing complete
Compose command with `stop monitor`. This also stops its UDP syslog receiver;
retain producer/container logs during the pause. `start monitor` resumes the retained
queue. To change its SMTP settings, edit the private environment/override and recreate
the monitor; a restart alone does not replace container environment values.
Do not clear the disk queue to suppress delivery. Monitor attachments are diagnostic
excerpts and can contain operational identifiers; grant its recipient role and log
access accordingly. See [bounded retries and recovery](background-delivery.md#system-error-mail).
