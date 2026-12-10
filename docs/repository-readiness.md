# Security and publication checklist

Phase 6.1 organization, dependency checks, production build, secret inspection and Git exclusions were confirmed by the developer. The latest working tree and audit output have not been independently reviewed. This is not a security certification.

## Before committing

- Review `git ls-files --others --exclude-standard` and `git status --short --ignored`.
- Exclude real `.env` files, database files and sidecars, virtual environments, node_modules, dist, .test-build, private reports, backups and raw logs.
- Keep `.env.example` free of real credentials. Keep the reviewed requirements and npm lockfile.
- Review source, archived documentation, screenshots and workflow files for secrets. Pattern scans are not comprehensive. Review provider logging for sensitive data.
- Stage explicit reviewed files only; inspect staged filenames and diff before commit. If a secret was ever committed, rotate it and remove it from history before publication.
- Create a private repository first; publish only after clean-clone and CI verification. Select a license explicitly before claiming open-source status.

## Design boundaries

The modern agent tools are read-only, separated from checkout. Checkout uses a hashed server-side key, strict validation and SQLite transactions. Browser session storage is not a secure vault; same-origin scripts can access it. Conversation identifiers are not authentication. Audit events are not tamper-proof. Legacy routes remain for compatibility; disable legacy confirmation in demos.

## Public hosting prerequisites

Implement full identity and authorization, rate/abuse controls, TLS, secure session handling, deployment-specific request security, database migration and persistence, backups, secret management, dependency monitoring and redacted logs. Review process-local rate limiting and SQLite contention before scaling. The Vite development proxy is not a production reverse proxy. No real payment processing is implemented.

## Next milestones

1. Selectively commit reviewed source and documentation.
2. Add GitHub Actions for backend tests, frontend tests, build and isolated recovery integration, without requiring live Groq credentials for mocked tests.
3. Verify clean clone with actual pinned dependencies and a new local database.
4. Decide whether to publish source publicly or pursue a separately hardened deployment.
