"""Optional plain-English explanation of an analysis, written by an LLM.

The core principle of PlanWise: deterministic rules FIND problems; the LLM only EXPLAINS
them. So the model receives the findings the rules already produced plus a compact outline
of the plan, and is told not to add problems of its own. It never decides anything:
findings, severities and suggestions in the response all come from the rules.

What is sent: node types, table/index names, row counts, timings, filter conditions
(they can contain constants from the query), and the findings.
What is NEVER sent: table data (EXPLAIN contains none), the connection string, the API key
(only in an HTTP header), or the raw plan JSON.

Robustness: timeout, one retry for temporary failures, an in-memory cache keyed by a hash
of the prompt, and a graceful fallback: any AI failure returns ai_summary = null plus an
ai_warning. An AI problem never fails the request.

Providers (AI_PROVIDER):
- "gemini": Google Gemini REST API (generateContent).
- "openai_compatible": any /chat/completions API (OpenAI, Groq, OpenRouter, Ollama...).
"""

import hashlib
import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings
from app.models.plan import PlanAnalysis, PlanNode
from app.observability import metrics

logger = logging.getLogger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"

MAX_PROMPT_NODES = 60  # huge plans are summarised
MAX_PROMPT_FINDINGS = 30  # the most severe ones come first
MAX_CONDITION_CHARS = 120
MAX_SUMMARY_CHARS = 4000
CACHE_SIZE = 256
RETRY_DELAY_SECONDS = 1.0
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}

SYSTEM_PROMPT = """\
You explain PostgreSQL query plans to application developers.

Rules you must follow:
- Use ONLY the plan outline and findings given. Do not invent problems, numbers, tables,
  columns or indexes that are not in the input.
- The findings were produced by a deterministic rules engine and are correct. Explain them;
  do not add new findings and do not contradict them.
- If there are no findings, say the plan looks healthy and briefly say why.
- Write short plain English: at most 6 sentences or bullet points. Say what the query does,
  where the time goes, why each finding matters, and which fix to try first.
- Do not write SQL except statements already given as suggestions."""


@dataclass(frozen=True)
class AIResult:
    summary: str | None
    warning: str | None = None


class AIError(Exception):
    """A failure talking to the provider. The message is safe to show (no secrets)."""


# ----------------------------------------------------------------------------- prompt


def build_prompt(analysis: PlanAnalysis) -> str:
    s = analysis.summary
    lines = ["PLAN SUMMARY"]
    lines.append(f"- analyzed (actually executed): {'yes' if s.analyzed else 'no, estimates only'}")
    if s.generic_plan:
        lines.append("- generic plan for a query with $n placeholders")
    if s.execution_time_ms is not None:
        lines.append(f"- execution time: {s.execution_time_ms:.1f} ms")
    lines.append(f"- total cost: {s.total_cost}, nodes: {s.node_count}")

    lines.append("")
    lines.append("PLAN OUTLINE (indented = child; #id = node id)")
    nodes = _outline(analysis.tree)
    lines.extend(nodes[:MAX_PROMPT_NODES])
    if len(nodes) > MAX_PROMPT_NODES:
        lines.append(f"... {len(nodes) - MAX_PROMPT_NODES} more nodes not shown")

    lines.append("")
    if analysis.findings:
        lines.append("FINDINGS (from the rules engine)")
        for f in analysis.findings[:MAX_PROMPT_FINDINGS]:
            lines.append(f"- [{f.severity.value}] {f.rule_id} at #{f.node_id}: {f.message}")
            lines.append(f"  suggestion: {f.suggestion}")
            if f.sql_suggestion:
                lines.append(f"  suggested SQL: {f.sql_suggestion}")
        if len(analysis.findings) > MAX_PROMPT_FINDINGS:
            hidden = len(analysis.findings) - MAX_PROMPT_FINDINGS
            lines.append(f"... {hidden} less severe findings not shown")
    else:
        lines.append("FINDINGS: none")
    return "\n".join(lines)


def _outline(root: PlanNode) -> list[str]:
    lines: list[str] = []
    stack: list[tuple[PlanNode, int]] = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        lines.append("  " * depth + _describe_node(node))
        stack.extend((child, depth + 1) for child in reversed(node.children))
    return lines


def _describe_node(n: PlanNode) -> str:
    kind = f"Parallel {n.node_type}" if n.parallel_aware else n.node_type
    parts = [f"#{n.id} {kind}"]
    if n.relation_name:
        parts.append(f"on {n.relation_name}")
    if n.index_name:
        parts.append(f"using {n.index_name}")
    rows = f"est rows {n.plan_rows:g}"
    if n.actual_rows is not None:
        rows += f", actual rows {n.actual_rows:g} x {n.actual_loops or 0:g} loops"
    parts.append(f"({rows})")
    if n.self_time_pct is not None:
        parts.append(f"self time {n.self_time_ms:.1f} ms = {n.self_time_pct:.0f}%")
    for label, cond in (("filter", n.filter), ("index cond", n.index_cond)):
        if cond:
            parts.append(f"{label}: {cond[:MAX_CONDITION_CHARS]}")
    return " ".join(parts)


# ----------------------------------------------------------------------------- client


class AIExplainer:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._settings = settings
        # Tests pass a client with httpx.MockTransport, so no real API is ever called.
        self._client = client or httpx.Client(timeout=settings.ai_timeout_seconds)
        self._cache: OrderedDict[str, str] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self._settings.ai_enabled

    def explain(self, analysis: PlanAnalysis) -> AIResult:
        if not self.enabled:
            return AIResult(None, "AI explanations are not enabled on this server (AI_PROVIDER)")

        prompt = build_prompt(analysis)
        key = self._cache_key(prompt)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)  # mark as recently used
                metrics.AI_CALLS.labels("cached").inc()
                return AIResult(self._cache[key])

        try:
            summary = self._call_with_retry(prompt)
        except AIError as exc:
            logger.warning("AI explanation failed: %s", exc)
            metrics.AI_CALLS.labels("failed").inc()
            return AIResult(None, f"AI explanation unavailable: {exc}")

        metrics.AI_CALLS.labels("ok").inc()
        with self._lock:
            self._cache[key] = summary
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)  # evict the least recently used
        return AIResult(summary)

    def _cache_key(self, prompt: str) -> str:
        s = self._settings
        raw = f"{s.ai_provider}\n{s.ai_model}\n{SYSTEM_PROMPT}\n{prompt}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _call_with_retry(self, prompt: str) -> str:
        try:
            return self._call(prompt)
        except _Retryable as first:
            logger.info("AI call failed (%s); retrying once", first)
            time.sleep(RETRY_DELAY_SECONDS)
            try:
                return self._call(prompt)
            except _Retryable as second:
                raise AIError(str(second)) from None

    def _call(self, prompt: str) -> str:
        url, headers, body = self._request(prompt)
        try:
            response = self._client.post(url, headers=headers, json=body)
        except httpx.TimeoutException:
            raise _Retryable("the AI provider timed out") from None
        except httpx.TransportError:
            raise _Retryable("could not reach the AI provider") from None

        if response.status_code in _RETRYABLE_STATUS:
            raise _Retryable(f"the AI provider returned HTTP {response.status_code}")
        if response.status_code >= 400:
            # 400/401/403/404: wrong key or model name. Retrying will not help.
            raise AIError(f"the AI provider returned HTTP {response.status_code}")

        try:
            text = self._extract_text(response.json())
        except (ValueError, KeyError, IndexError, TypeError):
            raise AIError("unexpected response from the AI provider") from None
        if not text or not text.strip():
            raise AIError("the AI provider returned an empty answer")
        return text.strip()[:MAX_SUMMARY_CHARS]

    def _request(self, prompt: str) -> tuple[str, dict[str, str], dict[str, Any]]:
        s = self._settings
        api_key = s.ai_api_key.get_secret_value() if s.ai_api_key else ""
        if not s.ai_model:
            raise AIError("AI_MODEL is not set")

        if s.ai_provider == "gemini":
            url = GEMINI_URL.format(model=s.ai_model)
            headers = {"x-goog-api-key": api_key}  # key in a header, never in the URL
            body: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2048},
            }
        else:
            base = (s.ai_base_url or OPENAI_DEFAULT_BASE_URL).rstrip("/")
            url = f"{base}/chat/completions"
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            body = {
                "model": s.ai_model,
                "temperature": 0.2,
                "max_tokens": 600,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
            }
        return url, headers, body

    def _extract_text(self, data: dict[str, Any]) -> str:
        if self._settings.ai_provider == "gemini":
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts)
        return data["choices"][0]["message"]["content"]


class _Retryable(AIError):
    """A temporary failure (timeout, 429, 5xx): worth one more try."""


def add_ai_summary(analysis: PlanAnalysis, explainer: AIExplainer) -> PlanAnalysis:
    result = explainer.explain(analysis)
    return analysis.model_copy(update={"ai_summary": result.summary, "ai_warning": result.warning})


# ----------------------------------------------------------------------------- lifecycle

_explainers: dict[tuple, AIExplainer] = {}
_explainers_lock = threading.Lock()


def explainer_for(settings: Settings) -> AIExplainer:
    """One explainer (one HTTP client, one cache) per AI configuration."""
    key = (
        settings.ai_provider,
        settings.ai_model,
        settings.ai_base_url,
        settings.ai_timeout_seconds,
        settings.ai_api_key.get_secret_value() if settings.ai_api_key else "",
    )
    with _explainers_lock:
        if key not in _explainers:
            _explainers[key] = AIExplainer(settings)
        return _explainers[key]
