"""Every number a rule compares against, in one place.

Rules never hard-code a threshold; they read ctx.thresholds. Tests can pass a tuned
Thresholds(...) to check boundaries, and a deployment could load its own values later.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Thresholds:
    # SEQ_SCAN_LARGE: a Seq Scan that reads many rows and throws most of them away.
    seq_scan_min_rows: int = 10_000  # rows read before it is worth reporting
    seq_scan_critical_rows: int = 100_000  # critical from here, warning below
    seq_scan_min_removed_ratio: float = 0.90  # share of rows discarded by the filter

    # ROW_ESTIMATE_MISMATCH: planner estimate vs actual rows (per loop).
    estimate_mismatch_ratio: float = 10.0
    estimate_mismatch_critical_ratio: float = 100.0
    estimate_mismatch_min_rows: int = 100  # ignore 1 vs 9 rows: harmless

    # NESTED_LOOP_LARGE: inner Seq Scan repeated at least this many times.
    nested_loop_min_loops: int = 1_000

    # TEMP_IO: info below this many MB written to temp files, warning at/above.
    temp_io_warning_mb: float = 10.0

    # HEAP_FETCHES: Index Only Scan visiting the table for more than this share of rows.
    heap_fetches_min_ratio: float = 0.10
    heap_fetches_min_rows: int = 100

    # SLOWEST_NODE: one node taking at least this share of the execution time.
    slowest_node_min_pct: float = 30.0
    slowest_node_min_execution_ms: float = 10.0  # a 0.05 ms query has no "hot spot"

    # Postgres block size (8 kB unless compiled differently): converts blocks to MB.
    block_size_kb: int = 8


DEFAULT_THRESHOLDS = Thresholds()
