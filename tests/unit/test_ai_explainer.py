"""The AI explainer, with a MOCKED HTTP layer: no real API is ever called.

New pattern: httpx.MockTransport. Instead of the network, every request goes to a Python
function we write (`handler`). It can inspect the request and return any response, or
raise a timeout. No mocking library needed; it is built into httpx.
"""

import json

import httpx
import pytest

from app.ai import explainer as explainer_module
from app.ai.explainer import SYSTEM_PROMPT, AIExplainer, add_ai_summary, build_prompt
from app.analysis.analyzer import analyze
from app.config import Settings
from tests.plan_helpers import load_plan

SECRET_KEY = "sk-test-SECRET-123"


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    # autouse=True: applies to every test in this file without being named.
    monkeypatch.setattr(explainer_module, "RETRY_DELAY_SECONDS", 0)


@pytest.fixture
def analysis():
    return analyze(load_plan("stale_stats_nested_loop"))


class Recorder:
    """A fake AI server: records requests and replies from a scripted list."""

    def __init__(self, *responses):
        self.requests: list[httpx.Request] = []
        self.responses = list(responses)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def body(self, i=0):
        return json.loads(self.requests[i].content)


def gemini_reply(text="The query scans events 30,000 times."):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})


def openai_reply(text="Plain English."):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def make_explainer(recorder, provider="gemini", **overrides):
    values = {
        "ai_provider": provider,
        "ai_api_key": SECRET_KEY,
        "ai_model": "test-model",
        "database_url": "postgresql://planwise_reader:DbPassw0rd@db.internal:5432/shop",
    } | overrides
    settings = Settings(_env_file=None, **values)
    client = httpx.Client(transport=httpx.MockTransport(recorder))
    return AIExplainer(settings, client=client)


# ----------------------------------------------------------------------------- providers


def test_gemini_request_and_response(analysis):
    server = Recorder(gemini_reply("  Fix the index first.  "))

    result = make_explainer(server).explain(analysis)

    assert result.summary == "Fix the index first."
    assert result.warning is None
    request = server.requests[0]
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/test-model:generateContent"
    )
    assert request.headers["x-goog-api-key"] == SECRET_KEY
    assert SECRET_KEY not in str(request.url)  # the key is never in the URL
    body = server.body()
    assert body["systemInstruction"]["parts"][0]["text"] == SYSTEM_PROMPT
    assert "NESTED_LOOP_LARGE" in body["contents"][0]["parts"][0]["text"]


def test_openai_compatible_request_and_response(analysis):
    server = Recorder(openai_reply("Plain English."))
    explainer = make_explainer(
        server, provider="openai_compatible", ai_base_url="http://localhost:11434/v1/"
    )

    result = explainer.explain(analysis)

    assert result.summary == "Plain English."
    request = server.requests[0]
    assert str(request.url) == "http://localhost:11434/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {SECRET_KEY}"
    messages = server.body()["messages"]
    assert [m["role"] for m in messages] == ["system", "user"]


def test_disabled_provider_makes_no_request(analysis):
    server = Recorder(gemini_reply())

    result = make_explainer(server, provider="none").explain(analysis)

    assert result.summary is None
    assert "not enabled" in result.warning
    assert server.requests == []


# ----------------------------------------------------------------------------- failures


def test_retries_once_after_a_temporary_failure(analysis):
    server = Recorder(httpx.Response(503), gemini_reply("Second time lucky."))

    result = make_explainer(server).explain(analysis)

    assert result.summary == "Second time lucky."
    assert len(server.requests) == 2


def test_gives_up_after_two_timeouts_without_raising(analysis):
    server = Recorder(httpx.ReadTimeout("slow"))

    result = make_explainer(server).explain(analysis)

    assert result.summary is None
    assert result.warning == "AI explanation unavailable: the AI provider timed out"
    assert len(server.requests) == 2  # the first try + exactly one retry


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_client_errors_are_not_retried(analysis, status):
    server = Recorder(httpx.Response(status, json={"error": f"bad key {SECRET_KEY}"}))

    result = make_explainer(server).explain(analysis)

    assert len(server.requests) == 1
    assert result.warning == f"AI explanation unavailable: the AI provider returned HTTP {status}"
    assert SECRET_KEY not in result.warning  # the provider's error body is never echoed


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"unexpected": True}),
        httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "  "}]}}]}),
        httpx.ConnectError("no route"),
    ],
    ids=["not-json", "wrong-shape", "empty-text", "connection-error"],
)
def test_any_failure_becomes_a_warning(analysis, reply):
    result = make_explainer(Recorder(reply)).explain(analysis)

    assert result.summary is None
    assert result.warning.startswith("AI explanation unavailable:")


def test_missing_model_name(analysis):
    server = Recorder(gemini_reply())

    result = make_explainer(server, ai_model="").explain(analysis)

    assert "AI_MODEL is not set" in result.warning
    assert server.requests == []


# ----------------------------------------------------------------------------- cache


def test_identical_requests_are_answered_from_the_cache(analysis):
    server = Recorder(gemini_reply("Cached answer."))
    explainer = make_explainer(server)

    first = explainer.explain(analysis)
    second = explainer.explain(analysis)

    assert first.summary == second.summary == "Cached answer."
    assert len(server.requests) == 1


def test_failures_are_not_cached(analysis):
    server = Recorder(httpx.Response(401), gemini_reply("Works now."))
    explainer = make_explainer(server)

    assert explainer.explain(analysis).summary is None
    assert explainer.explain(analysis).summary == "Works now."


def test_different_plans_are_cached_separately():
    server = Recorder(gemini_reply())
    explainer = make_explainer(server)

    explainer.explain(analyze(load_plan("seq_scan_large")))
    explainer.explain(analyze(load_plan("sort_spill_disk")))

    assert len(server.requests) == 2


# ----------------------------------------------------------------------------- prompt


def test_prompt_contains_the_plan_outline_and_every_finding(analysis):
    prompt = build_prompt(analysis)

    assert "#1 Nested Loop" in prompt
    assert "  #4 Seq Scan on campaigns" in prompt  # indented: a child of #1
    assert "actual rows 200 x 30000 loops" in prompt
    for finding in analysis.findings:
        assert finding.message in prompt
    assert "CREATE INDEX CONCURRENTLY ON campaigns (code);" in prompt


def test_prompt_for_a_healthy_plan_says_no_findings():
    assert "FINDINGS: none" in build_prompt(analyze(load_plan("good_index_scan")))


def test_secrets_never_reach_the_provider(analysis):
    server = Recorder(gemini_reply())

    make_explainer(server).explain(analysis)

    sent = server.requests[0].content.decode()
    assert "DbPassw0rd" not in sent
    assert "db.internal" not in sent
    assert SECRET_KEY not in sent  # only in the header


def test_system_prompt_forbids_inventing_problems():
    assert "Do not invent problems" in SYSTEM_PROMPT
    assert "do not add new findings" in SYSTEM_PROMPT


def test_huge_plans_are_truncated_in_the_prompt(monkeypatch, analysis):
    monkeypatch.setattr(explainer_module, "MAX_PROMPT_NODES", 2)

    prompt = build_prompt(analysis)

    assert "... 2 more nodes not shown" in prompt


def test_prompt_limits_the_number_of_findings(analysis):
    many = analysis.model_copy(update={"findings": analysis.findings * 100})

    prompt = build_prompt(many)

    assert prompt.count("suggestion: ") == 30
    assert "... 270 less severe findings not shown" in prompt


def test_settings_never_print_the_api_key():
    settings = Settings(_env_file=None, ai_api_key=SECRET_KEY)

    assert SECRET_KEY not in repr(settings)
    assert SECRET_KEY not in str(settings.ai_api_key)


def test_add_ai_summary_keeps_the_rule_findings(analysis):
    explained = add_ai_summary(analysis, make_explainer(Recorder(gemini_reply("Hi."))))

    assert explained.ai_summary == "Hi."
    assert explained.findings == analysis.findings  # the AI never changes findings
