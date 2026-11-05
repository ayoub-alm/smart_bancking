"""Business and AI metrics exposed to Prometheus (HTTP metrics come from the instrumentator)."""

from prometheus_client import Counter, Gauge, Histogram

TRANSITIONS = Counter("limit_request_transitions_total", "Workflow transitions", ["from_status", "to_status"])
DECISIONS = Counter("limit_request_decisions_total", "Human decisions", ["kind", "role"])
ACCESS_DENIED = Counter("access_denied_total", "Refused sensitive attempts", ["reason"])
STALE_CONFLICTS = Counter("optimistic_conflicts_total", "Rejected actions based on a stale version")
CONCURRENCY_CONFLICTS = Counter("open_request_conflicts_total", "Submissions refused by the one-open-request rule")
IDEMPOTENT_REPLAYS = Counter("idempotent_replays_total", "Requests answered from the idempotency store", ["endpoint"])

BANK_CALLS = Counter("bank_calls_total", "Calls to the simulated bank", ["kind", "outcome"])
BANK_LATENCY = Histogram("bank_call_latency_seconds", "Simulated bank latency", ["kind"])
OUTBOX_DEPTH = Gauge("outbox_pending_jobs", "Pending outbox jobs", ["kind"])
OUTBOX_DEAD = Gauge("outbox_dead_jobs", "Jobs that exhausted their retries")

LLM_CALLS = Counter("agent_llm_calls_total", "LLM calls", ["provider", "outcome"])
LLM_LATENCY = Histogram(
    "agent_llm_latency_seconds", "LLM call latency", ["provider"], buckets=(0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 30)
)
LLM_TOKENS = Counter("agent_llm_tokens_total", "Tokens consumed", ["provider"])
TOOL_CALLS = Counter("agent_tool_calls_total", "Agent tool calls", ["tool", "outcome"])
