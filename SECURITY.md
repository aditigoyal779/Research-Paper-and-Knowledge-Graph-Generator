# Security policy

## Reporting a vulnerability

Do not report suspected vulnerabilities in a public issue. Use GitHub's
private vulnerability reporting feature for this repository when available.
If private reporting is unavailable, contact the maintainers privately through
the contact information in the repository metadata.

Include the affected version, impact, reproduction steps, and any relevant
logs with secrets and personal data removed. Do not include real research
documents or credentials in a report.

## Authentication abuse controls

Both login endpoints use persistent rate-limit buckets in the application
database: 100 attempts per client IP, 20 per normalized account email, and 5
per IP/email pair in a 15-minute window. Bucket identifiers are HMACs keyed by
`AUTH_SECRET_KEY`; stale buckets are removed during login processing. SQLite
and PostgreSQL are supported, so replicas sharing the same database share the
limits. Keep `AUTH_SECRET_KEY` identical across replicas.

When deployed behind a reverse proxy, configure the server to trust forwarded
client addresses only from known proxy addresses. Never trust client-supplied
forwarding headers. These limits are a baseline control, not a replacement for
edge abuse monitoring or a deployment-specific WAF.

## Dependency audit exception

The CI dependency audit temporarily suppresses CVE-2026-137940 for Pillow.
FastEmbed brings Pillow in for optional image embedding, but this application
uses its text-embedding API only and does not call Pillow's ImageMath APIs or
accept TIFF image uploads. Reassess this exception when Pillow publishes a
fixed release or the application's image-processing behavior changes.
