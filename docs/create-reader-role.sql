-- Creates the read-only role PlanWise connects as, in YOUR database (not the demo one).
-- Run as a superuser or the database owner, connected to the database to analyze:
--
--   psql "<admin connection>" -v reader_password="'<a long random password>'" -f docs/create-reader-role.sql
--
-- Needs PostgreSQL 14+ (16+ for queries with $1 placeholders).

\set ON_ERROR_STOP on

CREATE ROLE planwise_reader LOGIN PASSWORD :reader_password CONNECTION LIMIT 10;

-- The right to connect to THIS database. Often everyone has it already, but hardened
-- servers (pgPulse's demo among them) revoke it from PUBLIC, and then the login fails with
-- "permission denied for database".
SELECT format('GRANT CONNECT ON DATABASE %I TO planwise_reader', current_database()) \gexec

-- EXPLAIN checks SELECT permission even when it only plans, so PlanWise needs SELECT on the
-- tables you want to analyze. Do NOT use pg_read_all_data instead: it also reads pg_authid,
-- the system table with every role's password hash.
-- Below: the public schema. Repeat the three lines for every other schema, e.g. sales.
-- ALTER DEFAULT PRIVILEGES covers tables that the role running this script creates later;
-- tables created by another role need a new GRANT SELECT (or ALTER DEFAULT PRIVILEGES
-- FOR ROLE that_role ...).
GRANT USAGE ON SCHEMA public TO planwise_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO planwise_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO planwise_reader;

-- Safety nets inside the database, independent of PlanWise's own code.
ALTER ROLE planwise_reader SET default_transaction_read_only = on;
ALTER ROLE planwise_reader SET statement_timeout = '10s';
ALTER ROLE planwise_reader SET lock_timeout = '1s';
ALTER ROLE planwise_reader SET idle_in_transaction_session_timeout = '30s';
