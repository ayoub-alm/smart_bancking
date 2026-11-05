"""Generate monitoring/grafana/dashboards/bank.json (python scripts/generate_dashboard.py)."""

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "monitoring" / "grafana" / "dashboards" / "bank.json"
DS = {"type": "prometheus", "uid": "prometheus"}
_id = 0


def panel(title, exprs, kind="timeseries", w=8, h=8, unit=None, legend="{{__name__}}", desc=""):
    global _id
    _id += 1
    targets = [{"datasource": DS, "expr": e, "legendFormat": l, "refId": chr(65 + i)} for i, (e, l) in enumerate(exprs)]
    p = {"id": _id, "type": kind, "title": title, "description": desc, "datasource": DS, "targets": targets,
         "gridPos": {"w": w, "h": h}, "fieldConfig": {"defaults": {}, "overrides": []}, "options": {}}
    if unit:
        p["fieldConfig"]["defaults"]["unit"] = unit
    if kind == "stat":
        p["options"] = {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "value"}
    return p


def row(title):
    global _id
    _id += 1
    return {"id": _id, "type": "row", "title": title, "collapsed": False, "gridPos": {"w": 24, "h": 1}, "panels": []}


panels = [
    row("Processus métier"),
    panel("Transitions d'état (par min)", [("sum by (to_status) (increase(limit_request_transitions_total[1m]))", "{{to_status}}")]),
    panel("Décisions humaines", [("sum by (kind, role) (increase(limit_request_decisions_total[5m]))", "{{role}} {{kind}}")], kind="barchart"),
    panel("Tentatives refusées", [("sum by (reason) (increase(access_denied_total[5m]))", "{{reason}}")],
          desc="Accès hors périmètre, séparation des tâches, dépassement de seuil, dossier incomplet..."),
    panel("Conflits de version (409)", [("sum(increase(optimistic_conflicts_total[1h]))", "versions périmées")], kind="stat", w=6, h=5),
    panel("Soumissions concurrentes bloquées", [("sum(increase(open_request_conflicts_total[1h]))", "bloquées")], kind="stat", w=6, h=5),
    panel("Rejeux idempotents", [("sum(increase(idempotent_replays_total[1h]))", "rejeux")], kind="stat", w=6, h=5),
    panel("Réplicas API actifs", [("count(up{job=\"api\"} == 1)", "api"), ("count(up{job=\"worker\"} == 1)", "worker")], kind="stat", w=6, h=5),
    row("Activation (banque simulée)"),
    panel("Appels banque par résultat", [("sum by (kind, outcome) (increase(bank_calls_total[5m]))", "{{kind}} {{outcome}}")]),
    panel("File d'attente outbox", [("max by (kind) (outbox_pending_jobs)", "en attente {{kind}}"), ("max(outbox_dead_jobs)", "en échec définitif")]),
    panel("Latence banque p95", [("histogram_quantile(0.95, sum by (le, kind) (rate(bank_call_latency_seconds_bucket[5m])))", "{{kind}}")], unit="s"),
    row("Agent IA"),
    panel("Appels LLM", [("sum by (provider, outcome) (increase(agent_llm_calls_total[5m]))", "{{provider}} {{outcome}}")]),
    panel("Latence LLM p50 / p95", [
        ("histogram_quantile(0.5, sum by (le) (rate(agent_llm_latency_seconds_bucket[5m])))", "p50"),
        ("histogram_quantile(0.95, sum by (le) (rate(agent_llm_latency_seconds_bucket[5m])))", "p95"),
    ], unit="s"),
    panel("Appels d'outils", [("sum by (tool, outcome) (increase(agent_tool_calls_total[5m]))", "{{tool}} {{outcome}}")]),
    panel("Tokens consommés (coût)", [("sum by (provider) (increase(agent_llm_tokens_total[1h]))", "{{provider}}")], kind="stat", w=6, h=5),
    row("HTTP"),
    panel("Requêtes / s par statut", [("sum by (job, status) (rate(http_requests_total[1m]))", "{{job}} {{status}}")], w=12),
    panel("Latence p95 par route", [
        ("histogram_quantile(0.95, sum by (le, handler) (rate(http_request_duration_seconds_bucket{job=\"api\"}[5m])))", "{{handler}}")
    ], w=12, unit="s"),
]

# simple left-to-right layout
x = y = row_h = 0
for p in panels:
    w, h = p["gridPos"]["w"], p["gridPos"]["h"]
    if p["type"] == "row" or x + w > 24:
        x, y = 0, y + row_h
        row_h = 0
    p["gridPos"].update({"x": x, "y": y})
    x += w
    row_h = max(row_h, h)
    if p["type"] == "row":
        x, y, row_h = 0, y + 1, 0

dashboard = {
    "uid": "bank-limit",
    "title": "Plafond temporaire – vue d'ensemble",
    "tags": ["bank", "workflow", "ai"],
    "timezone": "browser",
    "refresh": "10s",
    "time": {"from": "now-1h", "to": "now"},
    "schemaVersion": 39,
    "panels": panels,
}
OUT.write_text(json.dumps(dashboard, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"written {OUT}")
