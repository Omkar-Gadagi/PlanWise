# Changelog

## 1.0.0

First complete version.

- EXPLAIN plan parser with self times, rules engine with 10 rules, optional AI explanation
- `POST /analyze-plan` without a database, `POST /explain` with read-only execution
- Web UI with an accessible plan tree
- API keys with the roles viewer, analyst and operator; rate limits; audit log; Prometheus metrics
- Docker demo, production setup with HTTPS, integration with pgPulse

Security fixes made before this release:

- Errors raised by row values (`SELECT email::int ...`) no longer contain the value
- The executor refuses several commands in one request by itself, independently of the validator
- Deeply nested SQL and malformed numbers in plans give a clean error instead of a crash
- `/health` caches its database check, so it cannot be used to open many connections
