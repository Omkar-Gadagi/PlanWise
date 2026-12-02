-- =============================================================================
-- PlanWise example queries: one scenario per rule, against the demo "shop" DB.
--
-- Run the whole file as the read-only role (password: planwise_reader_pw):
--   Get-Content docs/example-queries.sql | docker exec -i -e PGPASSWORD=planwise_reader_pw planwise-db psql -h 127.0.0.1 -U planwise_reader -d shop
-- or open psql and paste one block at a time:
--   docker exec -it planwise-db psql -h 127.0.0.1 -U planwise_reader -d shop
--
-- Here plans are printed as text so they are readable in psql. PlanWise itself
-- runs EXPLAIN (..., FORMAT JSON) with the same options.
--
-- Machine-readable markers (used by scripts/capture_fixtures.py and the web UI):
--   -- @name:     unique scenario id (also the fixture file name)
--   -- @expects:  rules this plan should trigger ("none" = a healthy plan)
-- Some scenarios need a session setting (low work_mem etc.). Those are wrapped in
-- BEGIN READ ONLY ... SET LOCAL ... ROLLBACK, the same shape PlanWise uses, so the
-- setting never leaks into the next query.
-- Every block below was checked against the demo DB (Postgres 16).
-- =============================================================================


-- @name: seq_scan_large
-- @expects: SEQ_SCAN_LARGE, SLOWEST_NODE
-- "All orders of one customer". orders has 1,000,000 rows and NO index on
-- customer_id (a foreign key does not create one), so Postgres reads the whole
-- table (a parallel Seq Scan) and throws away ~999,980 rows to return ~20.
-- Fix: CREATE INDEX ON orders (customer_id);
EXPLAIN (ANALYZE, BUFFERS)
SELECT * FROM orders WHERE customer_id = 4242;


-- @name: good_index_scan
-- @expects: none
-- Contrast case: products.sku has a unique index, so this is a single Index Scan
-- that touches a handful of pages. PlanWise should report no problems.
EXPLAIN (ANALYZE, BUFFERS)
SELECT * FROM products WHERE sku = 'SKU-00042';


-- @name: stale_stats_nested_loop
-- @expects: ROW_ESTIMATE_MISMATCH, NESTED_LOOP_LARGE, SLOWEST_NODE
-- events was ANALYZEd before any 'purchase' rows existed, and autovacuum is off
-- for it. The planner estimates 1 row; 30,000 come back (30,000x off). Trusting
-- "1 row", it picks a Nested Loop whose inner side is a Seq Scan on campaigns:
-- that scan then runs 30,000 times (6,000,000 rows compared).
-- Fix: ANALYZE events;  (and an index on campaigns(code) for the join)
EXPLAIN (ANALYZE, BUFFERS)
SELECT e.id, c.name
FROM events e
JOIN campaigns c ON c.code = e.campaign_code
WHERE e.event_type = 'purchase';


-- @name: sort_spill_disk
-- @expects: SORT_SPILL_DISK, TEMP_IO, SLOWEST_NODE
-- ~35 MB of text sorted with the default work_mem (4MB): "external merge Disk".
-- Fix: raise work_mem for this session, or add an index matching the ORDER BY.
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, body FROM wide_notes ORDER BY body;


-- @name: hash_multi_batch
-- @expects: HASH_MULTI_BATCH, TEMP_IO, SLOWEST_NODE
-- The hash table for 50,000 customers does not fit in 1MB of work_mem, so the
-- Hash Join splits it into batches written to temporary files.
BEGIN READ ONLY;
SET LOCAL work_mem = '1MB';
EXPLAIN (ANALYZE, BUFFERS)
SELECT o.id, o.amount, c.email, c.full_name
FROM orders o
JOIN customers c ON c.id = o.customer_id;
ROLLBACK;


-- @name: lossy_bitmap
-- @expects: LOSSY_BITMAP, SLOWEST_NODE
-- With only 64kB of work_mem the bitmap cannot remember individual rows, so it
-- degrades to "whole page" (lossy) mode and every row on those pages must be
-- re-checked ("Heap Blocks: exact=... lossy=...").
-- The 5-day range is deliberate: at 7 days a Seq Scan costs almost the same, so the
-- plan flipped depending on which rows ANALYZE happened to sample.
BEGIN READ ONLY;
SET LOCAL work_mem = '64kB';
EXPLAIN (ANALYZE, BUFFERS)
SELECT count(*), sum(amount)
FROM orders
WHERE created_at >= '2024-03-01' AND created_at < '2024-03-06';
ROLLBACK;


-- @name: heap_fetches
-- @expects: HEAP_FETCHES
-- events has never been vacuumed, so its visibility map is empty. An Index Only
-- Scan cannot trust the index alone and visits the table for every row
-- ("Heap Fetches: 1000" for 1000 rows).
-- Fix: VACUUM events;
EXPLAIN (ANALYZE, BUFFERS)
SELECT user_id FROM events ORDER BY user_id LIMIT 1000;


-- @name: parallel_not_launched
-- @expects: PARALLEL_NOT_LAUNCHED, SLOWEST_NODE
-- The planner plans 2 parallel workers, but the server has none available
-- (simulated with max_parallel_workers = 0): "Workers Planned: 2, Launched: 0".
BEGIN READ ONLY;
SET LOCAL max_parallel_workers = 0;
EXPLAIN (ANALYZE, BUFFERS)
SELECT status, count(*) FROM orders GROUP BY status;
ROLLBACK;


-- @name: generic_plan_placeholder
-- @expects: SEQ_SCAN_LARGE
-- A query as pg_stat_statements stores it: $1 instead of the real value.
-- GENERIC_PLAN (Postgres 16+) plans it without a value. It cannot be combined
-- with ANALYZE, so only estimates are shown (no actual rows or timings). The
-- Note: without ANALYZE there is no "Rows Removed by Filter", so SEQ_SCAN_LARGE
-- has to judge from the table's size (pg_class.reltuples) instead. That
-- estimate-based mode arrives with real DB execution in Phase 3.
EXPLAIN (GENERIC_PLAN)
SELECT * FROM orders WHERE customer_id = $1;
