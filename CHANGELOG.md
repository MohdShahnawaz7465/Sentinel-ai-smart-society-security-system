# Changelog

All notable changes to Sentinel AI are documented here.

## [1.1.0] - 2026-12-31
### Security & Reliability
- Added explicit `scope: "resident"` claim to resident tokens and blocked non-resident/guard tokens in `verify_resident_token` (`api/auth.py`).
- Fixed the skipped assertion in `tests/test_companion_api_and_sface.py` (`if False else None`) so guard-as-resident rejection is actually tested.
- Replaced open `allow_origins=["*"]` with configurable `ALLOWED_ORIGINS` in `api/server.py` (documented in `.env.example`).
- Added HTTP security headers middleware (preserving `camera=(self)` for the guard QR scanner).
- Hardened `Dockerfile` with a non-root `appuser` and `/api/health` `HEALTHCHECK`.

### CI, Docs & Hygiene
- Enabled automatic CI runs on `push` and `pull_request` to `main` in `.github/workflows/ci.yml`.
- Added MIT `LICENSE`, `.gitattributes`, `pyproject.toml`, `requirements-dev.txt`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, PR template, and bug report template.
- Removed empty typo file `ui/styles.p`.

## [1.0.0] - 2026-12
- Desktop SaaS UI, YuNet + SFace 128-D face recognition, FastAPI resident & guard portals, and multi-society isolation foundation.
