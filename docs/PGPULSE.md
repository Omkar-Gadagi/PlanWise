# PlanWise and pgPulse together

[pgPulse](https://github.com/Omkar-Gadagi/pgpulse) shows which queries are slow. With this integration its query drawer
gets an **Analyze with PlanWise** button that shows why, and what to do about it.

![The pgPulse query drawer with a PlanWise finding](screenshots/pgpulse.png)

```
 Browser ──► pgPulse server ──(API key)──► PlanWise ──► demo_shop
 query id     looks up the SQL in           plans it,     as planwise_reader
 only         pg_stat_statements            never runs it
```

- The browser sends only a **query id**. The SQL comes from `pg_stat_statements`, so nobody can use pgPulse to send
  other SQL to PlanWise.
- The PlanWise key stays on the pgPulse server. It needs only the **analyst** role, so pgPulse could not run a query
  again even by mistake.
- Statements are stored with `$1` placeholders, so PlanWise uses a generic plan (PostgreSQL 16+).

## Setup on one computer

The ports do not collide: pgPulse uses 5433, 4000 and 5173; PlanWise uses 5434, 8000 and 5175.

**1. Add the code to pgPulse.** Skip this if your pgPulse already has the button. In the pgPulse folder:

```
git apply ../PlanWise/docs/integrations/pgpulse.patch
```

**2. Create the reader role in pgPulse's database.** pgPulse's own role can read statistics but no tables, and PlanWise
needs to plan queries on them. With pgPulse running, in the PlanWise folder (PowerShell):

```powershell
Get-Content docs/create-reader-role.sql | docker exec -i pgpulse-postgres-1 psql -U postgres -d demo_shop -v reader_password="'choose-a-password'"
```

The role can connect to `demo_shop`, but not to the `pgpulse` database with its users and sessions.

**3. Create a key for pgPulse:**

```
docker compose run --rm --no-deps api python -m app.cli create-key --name pgpulse --role analyst
```

**4. Point PlanWise at pgPulse's database**, in PlanWise's `.env`:

```dotenv
PLANWISE_DATABASE_URL=postgresql://planwise_reader:choose-a-password@host.docker.internal:5433/demo_shop
API_KEYS=<the entry printed in step 3>
```

Then `docker compose up -d --build`. To go back to PlanWise's own demo, remove the `PLANWISE_DATABASE_URL` line.

**5. Point pgPulse at PlanWise**, in pgPulse's `.env`, then `docker compose up -d --build` there too:

```dotenv
PLANWISE_URL=http://host.docker.internal:8000
PLANWISE_API_KEY=pw_...
```

Open http://localhost:5173, go to **Queries**, click a `SELECT` and press **Analyze with PlanWise**. In the demo,
`SELECT * FROM orders_archive WHERE customer_id = $1` gets an index suggestion.

> On Linux without Docker Desktop, containers cannot reach ports published on `127.0.0.1`. Put both projects on a shared
> Docker network there, and use `http://api:8000` as `PLANWISE_URL`.

## What the messages mean

| Message | Reason |
|---|---|
| PlanWise only analyzes SELECT statements | `INSERT`, `UPDATE`, `VACUUM` and so on are refused by design |
| could not analyze this statement | Postgres stores some statements in a form that is no longer valid SQL, such as `interval $1` |
| rejected the API key | `PLANWISE_API_KEY` is wrong or expired, or has the viewer role |
| Could not reach PlanWise | Wrong `PLANWISE_URL`, or PlanWise is not running |
