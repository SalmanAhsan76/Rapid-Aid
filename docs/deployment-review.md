# Rapid AID public demo release checklist

Keep the demo private until the release checks below pass. Use simulated incidents and fictitious identities throughout. The README defines Rapid AID as an academic simulation. Label the public landing page and reporting screen accordingly before accepting submissions.

## Release and recovery checks

The website excludes APKs. Remove any old cached downloads when upgrading a previously hosted copy. Follow the [Android release steps](../android/README.md) for separate distribution.

Compose runs prepare before the backend. On first start it creates recovery credentials in rapid_keys. On subsequent deployments it takes a [SQLite online backup](https://www.sqlite.org/backup.html) before database initialization. A failed snapshot blocks migration. The backup service runs immediately and every 24 hours while running. It keeps the newest 14 daily and 14 upgrade archives separately in rapid_backups. Each archive uses [OpenSSL CMS](https://docs.openssl.org/3.5/man1/openssl-cms/) with AES-256-GCM and is decrypted and integrity-checked before rotation. Allow space for temporary plaintext copies and use encrypted host storage.

1. Check `docker compose logs prepare backup` for verified backups. Monitor free space and alert if there is no successful daily backup for 26 hours. Run `docker compose exec backup python -m app.backup once` for an extra snapshot.
2. From a protected location outside the project, use absolute destinations with `docker compose cp backup:/keys /secure/key-store` and `docker compose cp backup:/backups /secure/archive-store`. Replace both example paths. Protect the private recovery.pem like a password. Save the keys separately from the archives and automate off-host copies using your hosting provider. Losing the host or deleting volumes can destroy both local copies.
3. On an isolated recovery machine with Python 3.12 and OpenSSL 3, run `python backend/app/backup.py restore ARCHIVE.cms recovery.pem NEW.sqlite3`. Supply real paths and a new filename. Verify report history, assignments and account access against the restored copy before switching databases. Restore the original keys volume as well when moving existing archives.
4. Set retention and deletion rules for photos, location history, sessions, logs and off-host backups. Only Compose runs the automatic backup workflow.

## Container and deployment checks

- Compose publishes only Caddy ports 80 and 443 and sets the frontend origin and secure cookie flag. Confirm the deployed firewall, HTTP redirect, certificate, and cookie attributes in staging. Verify sign-out and role boundaries using separate demo accounts.
- Neither application Dockerfile selects an unprivileged runtime user. Set a non-root user, restrict write access to required paths and verify SQLite initialization, image processing and Next.js caching. Use a separate frontend runtime stage to omit development tools. See [Docker build guidance](https://docs.docker.com/build/building/best-practices/).
- The Python requirements use ranges and the container tags are mutable. Lock tested dependencies, record image digests, and scan final images including FFmpeg and OS packages. Schedule updates and repeat checks for each release.
- Long-running services restart unless stopped. Configure host monitoring and resource limits. Test a cold start, service restart and disk-space alert. Caddy routes /health directly to the backend, so monitor the homepage and a proxied API flow separately. Confirm the facility notification connection lasts at least 24 seconds.
- Confirm request limits and traffic controls at the public edge, including media processing. Verify security headers, privacy-safe logging and alerts. Keep the database, backups and signing material outside public directories.

## Scope

This is a defensive release review of repository settings, packaging and available automated checks. It does not certify application security. Live infrastructure, device behavior, full application authorization coverage and recovery remain unverified.
