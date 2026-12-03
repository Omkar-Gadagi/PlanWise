# Deploying PlanWise

`docker-compose.yml` is a demo for your own computer. For a server, use `docker-compose.prod.yml`: your own
database, automatic HTTPS through Caddy, mandatory API keys, and no published port except 80 and 443.

## 1. Create the database role

In the database you want to analyze, as a superuser:

```
psql "<admin connection>" -v reader_password="'<a long random password>'" -f docs/create-reader-role.sql
```

The role can read every table, because `EXPLAIN` needs that permission. The script shows how to limit it to
some schemas. Prefer a **read replica** if you have one: `EXPLAIN ANALYZE` really runs queries.

## 2. Create API keys

```
docker compose build api
docker compose run --rm --no-deps api python -m app.cli create-key --name alice --role operator --days 90
```

Give each person and each program its own key. Then the audit log says who did what, and you can revoke one
without touching the others.

## 3. Configure and start

Point a DNS name at the server, then create `.env.production` (git-ignored):

```dotenv
DOMAIN=planwise.example.com
DATABASE_URL=postgresql://planwise_reader:<password>@<host>:5432/<database>?sslmode=require
API_KEYS=alice:operator:<hash>,pgpulse:analyst:<hash>
```

```
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
```

Caddy gets a TLS certificate by itself. Check it from outside:

```
python scripts/smoke_test.py --url https://planwise.example.com --key pw_...
```

(The example queries only exist in the demo database, so against your own database only the checks for health,
refused SQL, headers and authentication are meaningful.)

PlanWise refuses to start when a database or AI provider is configured without keys, when the public demo
password is used, or when CORS allows every origin.

### A public demo without a database

Leave `DATABASE_URL` and `API_KEYS` empty and run only the API and web images: people can paste plans, and there is
nothing behind it to attack. With a database, use `ANONYMOUS_ROLE=viewer` to keep pasting open and protect the rest.

## Releasing a new version

1. Set the version in `pyproject.toml`, `app/__init__.py` and `web/package.json`, and describe it in `CHANGELOG.md`.
2. Push to `main` and wait until CI is green.
3. `git tag v1.2.3; git push origin v1.2.3`. GitHub Actions checks that the versions match and publishes the release
   with the text from the changelog.

## Operating it

| Task | How |
|---|---|
| **Rotate a key** | Add the new entry to `API_KEYS`, restart, switch the client, remove the old entry, restart |
| **Revoke a key** | Remove its entry and run `up -d` again. Keys are read at startup |
| **Liveness / readiness** | `/health` is 200 while the process runs. `/ready` is 503 while the database is unreachable |
| **Metrics** | Prometheus scrapes `api:8000/metrics` inside the network, with an operator key as bearer token |
| **Audit trail** | `docker compose -f docker-compose.prod.yml logs api \| grep planwise.audit` |
| **Find one request** | Search the logs for the `X-Request-ID` from the response |
| **Update** | `git pull`, then the `up -d --build` command again |

Worth an alert: `planwise_explain_total{outcome="database_unavailable"}` rising, many `query_timeout` outcomes, and
`planwise_access_rejected_total{reason="unauthenticated"}` rising (somebody is guessing keys).

## Limits to know about

- **One API process.** The rate limiter and the AI cache are in memory. With several replicas, each counts on its own,
  so put a shared limit in the load balancer.
- **At most 5 database connections** are used at the same time. Further requests wait up to 5 seconds, then get a 503.
- **Backups:** PlanWise stores nothing. Only `.env.production` needs to be kept, in your secret store.
