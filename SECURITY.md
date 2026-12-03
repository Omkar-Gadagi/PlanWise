# Security

## Reporting a vulnerability

Please do not open a public issue. Use **Security → Report a vulnerability** on GitHub, which is private. Include the
request you sent and what you expected instead. Only the latest version gets fixes.

Especially interesting: SQL that gets past the validator *and* has an effect, table data in any response, a way around
the roles or rate limits, and secrets in logs or errors.

## What is protected, and how

| Threat | Protection |
|---|---|
| Writing to the database | Validator, `READ ONLY` transaction with `ROLLBACK`, role without write privileges |
| Several commands in one request | Validator, and Postgres' own Parse step, which refuses them |
| Reading table data | Only plans are returned; errors caused by row values are replaced with a fixed text |
| Overloading the database | Statement and lock timeouts, 5 connections, separate permission and limit for running queries |
| Stolen configuration | API keys are stored as SHA-256 hashes. `DATABASE_URL` and `AI_API_KEY` must be kept secret |
| Guessing keys | 256-bit keys, constant-time comparison, a limit on failed attempts per address |
| Script injection in the UI | React escapes all output; a strict Content-Security-Policy only allows our own files |
| Cross-site requests | No cookies: the key is sent explicitly in a header, so another site cannot use it |
| A break-in into a container | Non-root, read-only filesystem, no capabilities, resource limits |
| A manipulated dependency | Versions locked with hashes; weekly scans for known vulnerabilities |

## Known limits

- Whoever may run `EXPLAIN` can learn facts about the data from row counts. Give the analyst and operator roles only to
  people who may know them.
- The UI keeps the API key in `sessionStorage`, where scripts of the same page can read it. The Content-Security-Policy is
  the protection there.
- With AI enabled, filter conditions (which can contain constants from the query) are sent to the AI provider.
- Rate limits are per API process.
