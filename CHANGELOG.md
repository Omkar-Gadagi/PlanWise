# Changelog

## 1.0.0

First complete version.

- EXPLAIN plan parser with self times, rules engine with 10 rules, optional AI explanation
- `POST /analyze-plan` without a database, `POST /explain` with read-only execution
- Web UI with an accessible plan tree, in dark or light
- Search and filters for the plan and the findings
- Compare two runs, copy a Markdown report, cancel a running analysis
- Plans can be pasted straight from `psql`
- API keys with the roles viewer, analyst and operator; rate limits; audit log; Prometheus metrics
- Docker demo, production setup with HTTPS, integration with pgPulse

Security fixes made before this release:

- Errors raised by row values (`SELECT email::int ...`) no longer contain the value
- The executor refuses several commands in one request by itself, independently of the validator
- Deeply nested SQL and malformed numbers in plans give a clean error instead of a crash
- `/health` caches its database check, so it cannot be used to open many connections
- Results that arrive after signing out are thrown away

Other bugs fixed before this release:

- The time of a CTE was counted twice, so the hot spot could point at the wrong node
- Suggested `ANALYZE` and `VACUUM` statements quote unusual table names
- Tables and CTEs with names such as `lo_orders` are no longer mistaken for forbidden functions
- The web container finds the API again after the API container was recreated
- Planner settings with a typing mistake are reported instead of ignored
- The API recovers at once after a database restart
- Every error has the same form, with a readable `detail` and a `code`
