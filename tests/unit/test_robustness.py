"""Hostile and broken input: the API must answer 4xx, never crash with a 500.

The fuzz test takes real plans and corrupts them at random. A fixed seed makes every run
identical, so a failure can always be reproduced.
"""

import copy
import json
import random

import pytest

from app.errors import PlanParseError
from app.parsing.plan_parser import parse_explain
from tests.plan_helpers import explain_output, fixture_names, load_plan, make_node

URL = "/api/v1/analyze-plan"

NASTY_VALUES = [
    None, True, -1, 0, 1.5, -0.0, 10**17, 1e300, 10**400, float("nan"), float("inf"),
    "", "text", "\x00", [], {}, [None], {"Node Type": "X"},
]  # fmt: skip


def corrupt(value, rng):
    """Replace, delete or duplicate a few random entries anywhere in the plan."""
    value = copy.deepcopy(value)
    for _ in range(rng.randint(1, 4)):
        target = value
        while True:
            keys = list(target) if isinstance(target, dict) else list(range(len(target)))
            if not keys:
                break
            key = rng.choice(keys)
            if isinstance(target[key], dict | list) and target[key] and rng.random() < 0.7:
                target = target[key]
                continue
            if rng.random() < 0.2:
                del target[key]
            else:
                target[key] = rng.choice(NASTY_VALUES)
            break
    return value


@pytest.mark.parametrize("name", fixture_names())
def test_corrupted_plans_never_crash_the_server(make_client, name):
    client = make_client(rate_limit_per_minute=1_000_000)
    rng = random.Random(name)
    plan = load_plan(name)

    for _ in range(150):
        body = json.dumps({"plan": corrupt(plan, rng)})
        response = client.post(URL, content=body, headers={"Content-Type": "application/json"})

        assert response.status_code in (200, 400, 422), body
        json.loads(response.text, parse_constant=pytest.fail)  # no NaN/Infinity in our output


@pytest.mark.parametrize(
    "text",
    [
        "[" * 100_000,
        '[{"Plan": ' + "9" * 5000 + "}]",
        json.dumps(explain_output(make_node() | {"Total Cost": float("nan")})),
        json.dumps(explain_output(make_node() | {"Total Cost": 10**400})),
        json.dumps(explain_output(make_node() | {"Plan Width": 1.5})),
    ],
    ids=["deep-nesting", "5000-digit-number", "nan", "huge-int", "fractional-width"],
)
def test_pathological_plan_text_is_a_clean_error(text):
    with pytest.raises(PlanParseError):
        parse_explain(text)


def test_deeply_nested_request_body_is_a_client_error(make_client):
    body = '{"plan": ' + "[" * 100_000 + "]" * 100_000 + "}"

    response = make_client().post(URL, content=body, headers={"Content-Type": "application/json"})

    assert response.status_code in (400, 422)
