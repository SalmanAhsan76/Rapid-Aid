# Rapid AID

Rapid AID is an academic simulation of emergency reporting, resource allocation, and dispatch. It uses simulated incidents and vehicles.

## Local development

Use Python 3.11 or later, Node.js LTS, npm, and Git. Start FastAPI using the [backend setup](backend/README.md), then start Next.js using the [frontend setup](frontend/README.md). The homepage links to the user account portal and Office.

- [Development roadmap](Rapid_AID_Detailed_Development_Roadmap.pdf)
- [Draft API contract](docs/api-contract.md)
- [Frontend setup](frontend/README.md)

## Vercel, Render and Neon

Follow the [hosted demo setup](docs/hosted-demo.md) to deploy the frontend on Vercel and the API on Render with Neon PostgreSQL. For an existing SQLite database, read the optional transfer step **before** creating the Render service.

## Self-hosted Docker Compose deployment

Read the [release and recovery checklist](docs/deployment-review.md) before launch. Compose creates an encrypted backup before upgrading an existing database and runs a daily backup service. Export the recovery key and archives separately to protected off-host storage. APKs are distributed separately.

Point a domain's DNS to a server with Docker Compose and allow inbound ports 80 and 443. Copy `.env.example` to `.env`, set `DOMAIN` to the hostname, then run `docker compose up --build -d`. Caddy obtains HTTPS certificates. The backend and frontend communicate on the private Compose network, and the named `rapid_data` volume holds the SQLite database. Back up this volume and the Caddy data.

Create Office and operator accounts with `docker compose exec backend python -m app.create_admin` and `docker compose exec backend python -m app.create_operator`. Check `https://YOUR_DOMAIN/health`, sign in, approve a facility, and test a simulated report. If a proxy or managed platform is added, it must allow the facility notification request to remain open for at least 24 seconds. Follow [Android build instructions](android/README.md) to build APKs for the same origin.
