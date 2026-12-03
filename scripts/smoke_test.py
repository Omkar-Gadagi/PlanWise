"""End-to-end check of a RUNNING stack (docker compose), from the outside like a user.

    python scripts/smoke_test.py                                  # demo without keys
    python scripts/smoke_test.py --key pw_...                     # operator key, auth on

Standard library only. Exits with 1 if anything fails. Checks that every example in
docs/example-queries.sql triggers exactly its rules, that unsafe SQL is refused, and that
headers, limits and (with --key) authentication work through the web container.
"""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_fixtures import load_scenarios

failures: list[str] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok else f'  -> {detail}'}")
    if not ok:
        failures.append(name)


class Client:
    def __init__(self, base: str, key: str | None) -> None:
        self.base, self.key = base.rstrip("/"), key

    def call(self, path: str, body: Any = None, key: str | None = None) -> tuple[int, Any, Message]:
        """key: None = the default key, "" = send none."""
        key = self.key if key is None else key
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, _decode(response.read()), response.headers
        except urllib.error.HTTPError as error:
            if error.code == 429:  # our own rate limit: wait as told, like a good client
                time.sleep(int(error.headers["Retry-After"]))
                return self.call(path, body, key)
            return error.code, _decode(error.read()), error.headers


def _decode(raw: bytes) -> Any:
    try:
        return json.loads(raw)
    except ValueError:
        return raw.decode("utf-8", "replace")


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a running PlanWise stack")
    parser.add_argument("--url", default="http://127.0.0.1:5175")
    parser.add_argument("--key", help="an operator API key, when authentication is on")
    args = parser.parse_args()
    client = Client(args.url, args.key)

    status, body, _ = client.call("/health")
    check("health", status == 200 and body["database"] == "connected", body)

    for scenario in load_scenarios():
        match = re.match(r"EXPLAIN\s*\(([^)]*)\)\s*(.*)", scenario.explain_sql, re.DOTALL)
        assert match
        options, sql = match.groups()
        pattern = r"SET LOCAL\s+(\w+)\s*=\s*'?([^']*)'?$"
        settings = dict(re.findall(pattern, "\n".join(scenario.settings), re.I | re.M))
        status, body, _ = client.call(
            "/api/v1/explain", {"sql": sql, "analyze": "ANALYZE" in options, "settings": settings}
        )
        found = sorted({f["rule_id"] for f in body.get("findings", [])}) if status == 200 else body
        check(f"example {scenario.name}", found == sorted(scenario.expects), found)

    for sql, expected in {
        "DELETE FROM orders": (422, "not_a_select"),
        "SELECT 1; DROP TABLE orders": (422, "multiple_statements"),
        "SELECT pg_terminate_backend(1)": (422, "forbidden_function"),
        "SELECT pg_sleep(30)": (408, "query_timeout"),
        "SELECT email::int FROM customers": (400, "data_error"),
    }.items():
        status, body, _ = client.call("/api/v1/explain", {"sql": sql, "analyze": True})
        check(f"refused: {sql}", (status, body["code"]) == expected, (status, body))
        check("  without table data in the message", "example.com" not in str(body), body)

    status, body, _ = client.call("/api/v1/analyze-plan", {"plan": "x" * 2_500_000})
    check("2.5 MB body is refused", status == 413, status)

    status, page, headers = client.call("/")
    check("web page loads", status == 200 and "PlanWise" in page, status)
    csp = headers.get("Content-Security-Policy", "")
    check("strict CSP", "script-src 'self'" in csp and "unsafe" not in csp, csp)
    status, page, _ = client.call("/metrics")
    check("metrics are not public", "planwise_http" not in str(page), status)

    if args.key:
        for path in ("/api/v1/explain", "/api/v1/analyze-plan"):
            status, _, _ = client.call(path, {"sql": "SELECT 1", "plan": []}, key="")
            check(f"no key: {path}", status == 401, status)
        status, _, _ = client.call("/api/v1/session", key="pw_wrong")
        check("wrong key", status == 401, status)

    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
