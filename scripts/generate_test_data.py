#!/usr/bin/env python3
"""Generate realistic synthetic incident bundles for testing the framework."""

import json, os, random, shutil
from datetime import datetime, timedelta

def ts(offset_min: int = 0, base: datetime | None = None) -> str:
    base = base or datetime(2026, 12, 18, 14, 0, 0)
    return (base + timedelta(minutes=offset_min)).isoformat()

def write_jsonl(path: str, items: list[dict]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        for item in items:
            f.write(json.dumps(item) + "\n")

def write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)

def write_log(path: str, lines: list[str]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        for line in lines:
            f.write(line + "\n")

# ── Incident 001: Pipeline failure due to schema change ──────────────
def incident_001(base_dir: str) -> None:
    d = os.path.join(base_dir, "incident_001_pipeline_schema_change")
    if os.path.exists(d):
        shutil.rmtree(d)

    alerts = [
        {"id": "a001", "source": "dataproc", "severity": "critical", "message": "Pipeline orders_daily failed: schema mismatch on column 'customer_email'", "timestamp": ts(10), "resource": "dataproc:orders_daily"},
        {"id": "a002", "source": "dataproc", "severity": "high", "message": "Downstream dashboard sales_kpi showing stale data (last updated 2h ago)", "timestamp": ts(35), "resource": "bigquery:sales_kpi"},
        {"id": "a003", "source": "bigquery", "severity": "medium", "message": "Query timeout on sales_kpi dashboard: EXPIRED job timeout", "timestamp": ts(40), "resource": "bigquery:sales_kpi"},
    ]
    write_jsonl(os.path.join(d, "alerts.jsonl"), alerts)

    logs = [
        f"{ts(8)} ERROR dataproc [orders_daily] Step 'load_orders' failed: column 'customer_email' not found in source schema. Expected VARCHAR, got INT.",
        f"{ts(9)} ERROR dataproc [orders_daily] Step 'transform' skipped due to upstream failure.",
        f"{ts(30)} WARN bigquery [sales_kpi] Last refresh at {ts(-30)}, expected {ts(0)}. Data is stale.",
        f"{ts(38)} ERROR bigquery [sales_kpi] Query exceeded 300s limit, job cancelled.",
    ]
    write_log(os.path.join(d, "logs", "service.log"), logs)

    metrics = {
        "metrics": [
            {"timestamp": ts(0), "value": 42.5, "metric": "pipeline_success_rate", "labels": {"pipeline": "orders_daily"}},
            {"timestamp": ts(10), "value": 0.0, "metric": "pipeline_success_rate", "labels": {"pipeline": "orders_daily"}},
            {"timestamp": ts(10), "value": 950, "metric": "query_latency_ms", "labels": {"dataset": "sales_kpi"}},
            {"timestamp": ts(-30), "value": 320, "metric": "query_latency_ms", "labels": {"dataset": "sales_kpi"}},
        ]
    }
    write_json(os.path.join(d, "metrics", "service_metrics.json"), metrics)

    pipeline = [
        {"id": "pr001", "name": "orders_daily", "status": "failed", "started_at": ts(8), "finished_at": ts(10),
         "steps": [{"name": "extract", "status": "success"}, {"name": "load_orders", "status": "failed", "error": "column 'customer_email' not found"}, {"name": "transform", "status": "skipped"}],
         "error": "Schema mismatch: customer_email type changed from VARCHAR to INT"},
        {"id": "pr002", "name": "orders_daily", "status": "success", "started_at": ts(-1400), "finished_at": ts(-1398),
         "steps": [{"name": "extract", "status": "success"}, {"name": "load_orders", "status": "success"}, {"name": "transform", "status": "success"}], "error": None},
    ]
    write_json(os.path.join(d, "pipeline", "runs.json"), pipeline)

    changes = [
        {"id": "ch001", "type": "schema", "description": "Migration: ALTER TABLE orders RENAME customer_email TO user_email, change type to INT (foreign key)", "timestamp": ts(5), "author": "dev-team@company.com", "diff": "ALTER TABLE orders ALTER customer_email TYPE INT; ALTER TABLE orders RENAME customer_email TO user_email;", "files": ["migrations/20261218_001_renmail.sql"]},
        {"id": "ch002", "type": "deploy", "description": "Deployed order-service v2.4.1 with new email validation", "timestamp": ts(3), "author": "ci@company.com", "diff": "", "files": ["order-service/src/email.py"]},
    ]
    write_json(os.path.join(d, "changes", "changes.json"), changes)

    past = [
        {"id": "pi001", "title": "Schema migration broke downstream pipelines", "resolved_at": "2026-11-02T09:00:00Z", "root_cause": "Column rename in source table not propagated to downstream consumers", "resolution": "Added schema contract check before pipeline runs", "related_components": ["dataproc", "orders_daily", "bigquery"]},
        {"id": "pi002", "title": "Query timeout on sales dashboard", "resolved_at": "2026-10-15T14:00:00Z", "root_cause": "Unindexed column in WHERE clause", "resolution": "Added BigQuery index on the filtered column", "related_components": ["bigquery", "sales_kpi"]},
    ]
    write_json(os.path.join(d, "past_incidents", "history.json"), past)

# ── Incident 002: GCP service degradation ─────────────────────────────
def incident_002(base_dir: str) -> None:
    d = os.path.join(base_dir, "incident_002_gcp_degradation")
    if os.path.exists(d):
        shutil.rmtree(d)

    alerts = [
        {"id": "a101", "source": "gcp-cloudrun", "severity": "critical", "message": "Cloud Run service 'api-gateway' returning 503: QUOTA_EXCEEDED", "timestamp": ts(15), "resource": "cloudrun:api-gateway"},
        {"id": "a102", "source": "gcp-monitoring", "severity": "high", "message": "Cloud Run concurrency at 98% of quota (1000/1000)", "timestamp": ts(14), "resource": "cloudrun:api-gateway"},
        {"id": "a103", "source": "app", "severity": "high", "message": "Web app error rate spiked to 34% (threshold 5%)", "timestamp": ts(20), "resource": "web-app"},
    ]
    write_jsonl(os.path.join(d, "alerts.jsonl"), alerts)

    logs = [
        f"{ts(15)} ERROR cloudrun [api-gateway] 503 QUOTA_EXCEEDED: maximum concurrent instances reached",
        f"{ts(16)} WARN cloudrun [api-gateway] Scaling down: 1000 instances, quota limit reached",
        f"{ts(20)} ERROR web-app [frontend] Fetch failed: 503 from /api/orders (retry 3/3 exhausted)",
    ]
    write_log(os.path.join(d, "logs", "service.log"), logs)

    metrics = {
        "metrics": [
            {"timestamp": ts(0), "value": 240, "metric": "cloudrun_concurrent_instances", "labels": {"service": "api-gateway"}},
            {"timestamp": ts(14), "value": 1000, "metric": "cloudrun_concurrent_instances", "labels": {"service": "api-gateway"}},
            {"timestamp": ts(14), "value": 1000, "metric": "cloudrun_quota_limit", "labels": {"service": "api-gateway"}},
            {"timestamp": ts(20), "value": 34.0, "metric": "error_rate_pct", "labels": {"service": "web-app"}},
        ]
    }
    write_json(os.path.join(d, "metrics", "service_metrics.json"), metrics)

    pipeline = []
    write_json(os.path.join(d, "pipeline", "runs.json"), pipeline)

    changes = [
        {"id": "ch101", "type": "infra", "description": "Increased traffic: Black Friday campaign started, 4x expected load", "timestamp": ts(-60), "author": "marketing", "diff": "", "files": []},
    ]
    write_json(os.path.join(d, "changes", "changes.json"), changes)

    past = [
        {"id": "pi101", "title": "Cloud Run quota exhaustion during promo", "resolved_at": "2026-11-20T18:00:00Z", "root_cause": "Promo traffic exceeded default Cloud Run concurrency quota", "resolution": "Requested quota increase to 5000, added autoscaling buffer", "related_components": ["cloudrun", "api-gateway"]},
    ]
    write_json(os.path.join(d, "past_incidents", "history.json"), past)

# ── Incident 003: Auth/credential expiry ──────────────────────────────
def incident_003(base_dir: str) -> None:
    d = os.path.join(base_dir, "incident_003_auth_expiry")
    if os.path.exists(d):
        shutil.rmtree(d)

    alerts = [
        {"id": "a201", "source": "gcp-iam", "severity": "critical", "message": "Service account 'etl-runner@company.iam' credential expired, 401 on all GCS reads", "timestamp": ts(5), "resource": "gcs:etl-bucket"},
        {"id": "a202", "source": "dataproc", "severity": "high", "message": "Pipeline etl_daily failed: GCS ACCESS_DENIED (401)", "timestamp": ts(6), "resource": "dataproc:etl_daily"},
    ]
    write_jsonl(os.path.join(d, "alerts.jsonl"), alerts)

    logs = [
        f"{ts(5)} ERROR gcs [etl-runner] 401 Unauthorized: OAuth token expired at {ts(-53280)}, last refreshed 36 days ago",
        f"{ts(6)} ERROR dataproc [etl_daily] Step 'load_gcs' failed: GCS ACCESS_DENIED (401) on gs://etl-bucket/raw/orders/",
    ]
    write_log(os.path.join(d, "logs", "service.log"), logs)

    metrics = {"metrics": [{"timestamp": ts(5), "value": 401, "metric": "gcs_http_status", "labels": {"service": "etl-runner"}}]}
    write_json(os.path.join(d, "metrics", "service_metrics.json"), metrics)

    pipeline = [
        {"id": "pr201", "name": "etl_daily", "status": "failed", "started_at": ts(5), "finished_at": ts(6),
         "steps": [{"name": "load_gcs", "status": "failed", "error": "GCS 401 Unauthorized"}], "error": "Credential expired"},
    ]
    write_json(os.path.join(d, "pipeline", "runs.json"), pipeline)

    changes = [
        {"id": "ch201", "type": "auth", "description": "Service account etl-runner key rotated, new key not yet deployed to all runners", "timestamp": ts(-43200), "author": "security-team", "diff": "", "files": ["infra/iam/service-accounts/etl-runner.json"]},
    ]
    write_json(os.path.join(d, "changes", "changes.json"), changes)

    past = []
    write_json(os.path.join(d, "past_incidents", "history.json"), past)

# ── Incident 004: False alarm ─────────────────────────────────────────
def incident_004(base_dir: str) -> None:
    d = os.path.join(base_dir, "incident_004_false_alarm")
    if os.path.exists(d):
        shutil.rmtree(d)

    alerts = [
        {"id": "a301", "source": "monitoring", "severity": "low", "message": "Latency p99 briefly spiked to 1200ms (threshold 1000ms) for 12s", "timestamp": ts(5), "resource": "api:orders"},
    ]
    write_jsonl(os.path.join(d, "alerts.jsonl"), alerts)

    logs = [
        f"{ts(5)} WARN api [orders] p99 latency 1200ms > 1000ms threshold (transient GC pause)",
    ]
    write_log(os.path.join(d, "logs", "service.log"), logs)

    metrics = {"metrics": [
        {"timestamp": ts(4), "value": 450, "metric": "latency_p99_ms", "labels": {"service": "orders"}},
        {"timestamp": ts(5), "value": 1200, "metric": "latency_p99_ms", "labels": {"service": "orders"}},
        {"timestamp": ts(6), "value": 480, "metric": "latency_p99_ms", "labels": {"service": "orders"}},
    ]}
    write_json(os.path.join(d, "metrics", "service_metrics.json"), metrics)
    write_json(os.path.join(d, "pipeline", "runs.json"), [])
    write_json(os.path.join(d, "changes", "changes.json"), [])
    write_json(os.path.join(d, "past_incidents", "history.json"), [])

import sys
sys.path.insert(0, r'D:\Hackathons\Shasstra FedeX')

def main():
    base = os.path.join(os.getcwd(), "..", "data", "incidents")
    base = os.path.normpath(base)
    os.makedirs(base, exist_ok=True)
    incident_001(base)
    incident_002(base)
    incident_003(base)
    incident_004(base)
    print(f"[OK] Generated 4 test incidents in {base}")
    for d in sorted(os.listdir(base)):
        print(f"   {d}")

if __name__ == "__main__":
    main()
