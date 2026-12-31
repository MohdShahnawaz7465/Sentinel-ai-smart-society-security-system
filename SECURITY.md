# Security Policy

## Reporting a Vulnerability
Please report security vulnerabilities privately via GitHub Security Advisories rather than opening a public issue.

## Security Safeguards
- **Scoped signed session tokens:** Resident and guard tokens carry explicit `scope` claims (`resident` vs `guard`) signed with HMAC-SHA256 and verified via `hmac.compare_digest`.
- **Password storage:** User accounts hash passwords with salted `PBKDF2-SHA256`.
- **Multi-society isolation:** `ContextVar` society sessions partition residents, staff, visitors, complaints, SOS alerts, and face datasets.
- **API hardening:** Configurable `ALLOWED_ORIGINS` CORS allowlist and security response headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`).
- **Deployment note:** Always set a strong random `SENTINEL_API_SECRET` and explicit `ALLOWED_ORIGINS` outside local LAN demos.
