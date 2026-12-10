-- =============================================================================
-- PlanWise demo database ("shop").
--
-- Runs once, automatically, the first time the Docker volume is created
-- (docker-entrypoint-initdb.d). It runs as the superuser inside database "shop".
-- To re-run it:  docker compose down -v ; docker compose up -d db
--
-- Every table exists to trigger one or more PlanWise rules. See
-- docs/example-queries.sql for the query that goes with each scenario.
-- Data is random but DETERMINISTIC: setseed() fixes random() for this session,
-- so every machine gets the same rows and (mostly) the same plans.
-- =============================================================================

\set ON_ERROR_STOP on

SELECT setseed(0.42);

-- -----------------------------------------------------------------------------
-- 1. The read-only role PlanWise connects as (defence in depth, layer 3).
--    Even if the SQL validator had a bug, this role cannot write anything.
--    The password is a DEMO value; in a real deployment use a secret.
-- -----------------------------------------------------------------------------
CREATE ROLE planwise_reader LOGIN PASSWORD 'planwise_reader_pw' CONNECTION LIMIT 20;

-- EXPLAIN needs SELECT permission even when it only plans. The grant on the demo tables
-- is at the END of this file, after they exist. Deliberately NOT pg_read_all_data: that
-- role also reads pg_authid, the system table with every role's password hash.

-- Every transaction this role opens is read-only unless it explicitly asks
-- otherwise, and PlanWise never asks otherwise.
ALTER ROLE planwise_reader SET default_transaction_read_only = on;
-- Server-side safety nets, in case the app forgets its own SET LOCAL.
ALTER ROLE planwise_reader SET statement_timeout = '10s';
ALTER ROLE planwise_reader SET lock_timeout = '1s';
ALTER ROLE planwise_reader SET idle_in_transaction_session_timeout = '30s';

GRANT CONNECT ON DATABASE shop TO planwise_reader;
-- Nobody but the owner may create objects in public (already the default in PG15+).
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- -----------------------------------------------------------------------------
-- 2. customers: 50,000 rows.
-- -----------------------------------------------------------------------------
CREATE TABLE customers (
    id          bigint PRIMARY KEY,
    email       text        NOT NULL UNIQUE,
    full_name   text        NOT NULL,
    country     char(2)     NOT NULL,
    created_at  timestamptz NOT NULL
);

INSERT INTO customers (id, email, full_name, country, created_at)
SELECT
    g,
    'customer' || g || '@example.com',
    'Customer ' || g,
    (ARRAY['IN', 'US', 'DE', 'GB', 'FR', 'BR', 'JP', 'CA'])[1 + floor(random() * 8)::int],
    timestamptz '2022-01-01' + random() * interval '1000 days'
FROM generate_series(1, 50000) AS g;

-- -----------------------------------------------------------------------------
-- 3. products: 5,000 rows, WELL INDEXED. The "good query" contrast case.
-- -----------------------------------------------------------------------------
CREATE TABLE products (
    id        bigint PRIMARY KEY,
    sku       text           NOT NULL UNIQUE,
    name      text           NOT NULL,
    category  text           NOT NULL,
    price     numeric(10, 2) NOT NULL
);

INSERT INTO products (id, sku, name, category, price)
SELECT
    g,
    'SKU-' || lpad(g::text, 5, '0'),
    'Product ' || g,
    (ARRAY['books', 'games', 'garden', 'kitchen', 'music', 'sports', 'tools', 'toys'])
        [1 + floor(random() * 8)::int],
    round((5 + random() * 495)::numeric, 2)
FROM generate_series(1, 5000) AS g;

CREATE INDEX products_category_price_idx ON products (category, price);

-- -----------------------------------------------------------------------------
-- 4. orders: 1,000,000 rows with NO index on customer_id.
--    The classic mistake: a foreign key does NOT create an index in Postgres.
--    -> SEQ_SCAN_LARGE ("orders of customer X" scans 1M rows)
--    created_at is random (not correlated with physical order) and indexed,
--    so date-range queries use a Bitmap Heap Scan -> LOSSY_BITMAP with low work_mem.
-- -----------------------------------------------------------------------------
CREATE TABLE orders (
    id           bigint PRIMARY KEY,
    customer_id  bigint         NOT NULL,
    product_id   bigint         NOT NULL,
    status       text           NOT NULL,
    amount       numeric(10, 2) NOT NULL,
    created_at   timestamptz    NOT NULL
);

INSERT INTO orders (id, customer_id, product_id, status, amount, created_at)
SELECT
    g,
    1 + floor(random() * 50000)::bigint,
    1 + floor(random() * 5000)::bigint,
    CASE
        WHEN r < 0.80 THEN 'delivered'
        WHEN r < 0.90 THEN 'shipped'
        WHEN r < 0.98 THEN 'pending'
        ELSE 'cancelled'
    END,
    round((5 + random() * 495)::numeric, 2),
    timestamptz '2024-01-01' + random() * interval '730 days'
FROM (SELECT g, random() AS r FROM generate_series(1, 1000000) AS g) AS s;

-- Added after the bulk insert (much faster than checking 1M rows one by one).
ALTER TABLE orders ADD CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id) REFERENCES customers (id);
ALTER TABLE orders ADD CONSTRAINT orders_product_fk  FOREIGN KEY (product_id)  REFERENCES products (id);
CREATE INDEX orders_created_at_idx ON orders (created_at);
-- Deliberately NOT created:  CREATE INDEX ON orders (customer_id);

-- -----------------------------------------------------------------------------
-- 5. campaigns: 200 marketing campaigns, NO index on code (the join key).
--    Joined from events below -> NESTED_LOOP_LARGE (Seq Scan as the inner side,
--    repeated once per outer row).
-- -----------------------------------------------------------------------------
CREATE TABLE campaigns (
    id    bigint PRIMARY KEY,
    code  text NOT NULL,
    name  text NOT NULL
);

INSERT INTO campaigns (id, code, name)
SELECT g, 'CMP-' || lpad(g::text, 3, '0'), 'Campaign ' || g
FROM generate_series(1, 200) AS g;

-- -----------------------------------------------------------------------------
-- 6. events: STALE STATISTICS on purpose -> ROW_ESTIMATE_MISMATCH.
--    a) autovacuum (which also runs auto-ANALYZE) is disabled for this table.
--    b) 200k rows are loaded with NO 'purchase' events, then ANALYZE runs.
--    c) 30k 'purchase' events are inserted AFTER the ANALYZE.
--    The planner's statistics still say "purchase does not exist", so it
--    estimates ~1 row for event_type = 'purchase' while 30,000 come back.
--    That bad estimate also makes it pick a Nested Loop -> NESTED_LOOP_LARGE.
--    The table is never vacuumed either, so its visibility map is empty and an
--    Index Only Scan must visit the heap for every row -> HEAP_FETCHES.
-- -----------------------------------------------------------------------------
CREATE TABLE events (
    id             bigint      PRIMARY KEY,
    user_id        bigint      NOT NULL,
    event_type     text        NOT NULL,
    campaign_code  text,
    created_at     timestamptz NOT NULL
) WITH (autovacuum_enabled = false);

INSERT INTO events (id, user_id, event_type, campaign_code, created_at)
SELECT
    g,
    1 + floor(random() * 50000)::bigint,
    (ARRAY['page_view', 'page_view', 'page_view', 'click', 'add_to_cart'])
        [1 + floor(random() * 5)::int],
    NULL,
    timestamptz '2025-01-01' + random() * interval '300 days'
FROM generate_series(1, 200000) AS g;

ANALYZE events;  -- statistics are taken NOW, before any purchase exists

INSERT INTO events (id, user_id, event_type, campaign_code, created_at)
SELECT
    200000 + g,
    1 + floor(random() * 50000)::bigint,
    'purchase',
    'CMP-' || lpad((1 + floor(random() * 200))::int::text, 3, '0'),
    timestamptz '2025-10-28' + random() * interval '30 days'
FROM generate_series(1, 30000) AS g;

CREATE INDEX events_user_id_idx ON events (user_id);

-- -----------------------------------------------------------------------------
-- 7. wide_notes: 100,000 rows with ~320-character text bodies (~35 MB).
--    Sorting it by body needs far more than the default work_mem (4MB), so the
--    sort spills to disk -> SORT_SPILL_DISK + TEMP_IO.
--    Hash-joining it with orders -> HASH_MULTI_BATCH.
-- -----------------------------------------------------------------------------
CREATE TABLE wide_notes (
    id        bigint PRIMARY KEY,
    order_id  bigint NOT NULL,
    title     text   NOT NULL,
    body      text   NOT NULL
);

INSERT INTO wide_notes (id, order_id, title, body)
SELECT
    g,
    1 + floor(random() * 1000000)::bigint,
    'Note ' || g,
    repeat(md5(random()::text), 10)
FROM generate_series(1, 100000) AS g;

-- -----------------------------------------------------------------------------
-- 8. Fresh statistics and visibility maps for every table EXCEPT events.
-- -----------------------------------------------------------------------------
VACUUM ANALYZE customers;
VACUUM ANALYZE products;
VACUUM ANALYZE orders;
VACUUM ANALYZE campaigns;
VACUUM ANALYZE wide_notes;

-- -----------------------------------------------------------------------------
-- 9. Read access for PlanWise: the demo tables only, not the system tables.
--    Tables created later in public are included automatically.
-- -----------------------------------------------------------------------------
GRANT USAGE ON SCHEMA public TO planwise_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO planwise_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO planwise_reader;
