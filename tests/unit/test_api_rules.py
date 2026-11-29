"""GET /api/v1/rules."""


def test_lists_all_ten_rules_in_order(make_client):
    response = make_client(database_url=None).get("/api/v1/rules")

    assert response.status_code == 200
    rules = response.json()
    assert [r["id"] for r in rules] == [
        "SEQ_SCAN_LARGE",
        "ROW_ESTIMATE_MISMATCH",
        "SORT_SPILL_DISK",
        "HASH_MULTI_BATCH",
        "NESTED_LOOP_LARGE",
        "TEMP_IO",
        "LOSSY_BITMAP",
        "HEAP_FETCHES",
        "SLOWEST_NODE",
        "PARALLEL_NOT_LAUNCHED",
    ]
    for rule in rules:
        assert set(rule) == {"id", "title", "severity", "description", "docs_url"}
        assert rule["severity"] in {"critical", "warning", "info"}
        assert rule["title"] and rule["description"]
