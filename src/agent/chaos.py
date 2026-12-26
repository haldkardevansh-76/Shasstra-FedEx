"""Chaos Mode: judge-chosen fault injection into a synthetic bundle.

A judge picks a fault; this module deterministically generates a fresh
incident bundle (alerts/logs/metrics/changes/pipeline runs) under the
output directory and the *same* read-only pipeline investigates it.
Nothing is injected into any real system — the "chaos" is a generated
evidence bundle, labelled synthetic, written only under ``output/``.

Six faults: the four classic classes plus two novel combinations with
distraction suspects (a deploy that looks guilty but is innocent).
"""

from __future__ import annotations

import json
import os

FAULTS: dict[str, dict] = {
    "schema_rename": {
        "label": "Schema rename breaks downstream pipeline",
        "expected_keywords": ("schema", "column", "migration"),
        "expect_false_alarm": False,
    },
    "credential_expiry": {
        "label": "Service-account credential expires mid-schedule",
        "expected_keywords": ("credential", "expired"),
        "expect_false_alarm": False,
    },
    "quota_exceeded": {
        "label": "Cloud quota ceiling hit under load",
        "expected_keywords": ("quota",),
        "expect_false_alarm": False,
    },
    "latency_false_alarm": {
        "label": "Latency spike — real incident or noise?",
        "expected_keywords": (),
        "expect_false_alarm": True,
    },
    "iam_revoked_deploy_distraction": {
        "label": "IAM permission revoked (deploy looks guilty)",
        "expected_keywords": ("iam", "permission", "credential"),
        "expect_false_alarm": False,
    },
    "data_quality_null_spike": {
        "label": "Upstream sends null-spike partition",
        "expected_keywords": ("null", "data", "duplicate", "malformed"),
        "expect_false_alarm": False,
    },
}

_T = "2026-12-29T10:{minute:02d}:00"


def _bundle(fault: str) -> dict:
    """Deterministic synthetic bundle content per fault."""
    if fault == "schema_rename":
        return {
            "alerts": [
                {"id": "c001", "source": "dataproc", "severity": "critical",
                 "message": "Pipeline payments_daily failed: schema mismatch on column 'payer_email'",
                 "timestamp": _T.format(minute=10), "resource": "dataproc:payments_daily"},
                {"id": "c002", "source": "bigquery", "severity": "high",
                 "message": "Dashboard revenue_kpi stale, last updated 2h ago",
                 "timestamp": _T.format(minute=25), "resource": "bigquery:revenue_kpi"}],
            "logs": [
                f"{_T.format(minute=8)} ERROR dataproc [payments_daily] Step 'load_payments' failed: column 'payer_email' not found in source schema.",
                f"{_T.format(minute=9)} ERROR dataproc [payments_daily] Step 'transform' skipped due to upstream failure."],
            "changes": [
                {"id": "cc001", "type": "schema",
                 "description": "Migration: ALTER TABLE payments RENAME payer_email TO payer_contact_email",
                 "timestamp": _T.format(minute=5), "author": "chaos-mode",
                 "diff": "ALTER TABLE payments RENAME payer_email TO payer_contact_email;",
                 "files": ["migrations/chaos_rename.sql"]},
                {"id": "cc002", "type": "deploy",
                 "description": "Deployed payments-api v3.1.0 with retry tuning",
                 "timestamp": _T.format(minute=3), "author": "ci",
                 "diff": "", "files": ["payments-api/src/retry.py"]}],
            "metrics": [{"timestamp": _T.format(minute=10), "value": 0.0,
                         "metric": "pipeline_success_rate",
                         "labels": {"pipeline": "payments_daily"}}],
            "runs": [{"id": "cr001", "name": "payments_daily", "status": "failed",
                      "started_at": _T.format(minute=8),
                      "finished_at": _T.format(minute=10),
                      "steps": [{"name": "load_payments", "status": "failed",
                                 "error": "column 'payer_email' not found"}],
                      "error": "Schema mismatch: payer_email renamed"}],
            "past": [],
        }
    if fault == "credential_expiry":
        return {
            "alerts": [
                {"id": "c101", "source": "gcp-iam", "severity": "critical",
                 "message": "Service account 'ingest-runner@company.iam' credential expired, 401 on all storage reads",
                 "timestamp": _T.format(minute=5), "resource": "gcs:ingest-bucket"},
                {"id": "c102", "source": "dataproc", "severity": "high",
                 "message": "Pipeline ingest_daily failed: ACCESS_DENIED (401)",
                 "timestamp": _T.format(minute=6), "resource": "dataproc:ingest_daily"}],
            "logs": [
                f"{_T.format(minute=5)} ERROR gcs [ingest-runner] 401 Unauthorized: OAuth token expired, credential expired 2 days ago",
                f"{_T.format(minute=6)} ERROR dataproc [ingest_daily] Step 'load_gcs' failed: ACCESS_DENIED (401)"],
            "changes": [
                {"id": "cc101", "type": "auth",
                 "description": "Service account ingest-runner key rotated, new key not deployed to all runners",
                 "timestamp": "2026-11-29T10:00:00", "author": "security-team",
                 "diff": "", "files": ["infra/iam/ingest-runner.json"]}],
            "metrics": [{"timestamp": _T.format(minute=5), "value": 401,
                         "metric": "gcs_http_status",
                         "labels": {"service": "ingest-runner"}}],
            "runs": [{"id": "cr101", "name": "ingest_daily", "status": "failed",
                      "started_at": _T.format(minute=5),
                      "finished_at": _T.format(minute=6),
                      "steps": [{"name": "load_gcs", "status": "failed",
                                 "error": "401 Unauthorized"}],
                      "error": "Credential expired"}],
            "past": [],
        }
    if fault == "quota_exceeded":
        return {
            "alerts": [
                {"id": "c201", "source": "gcp-cloudrun", "severity": "critical",
                 "message": "Cloud Run service 'checkout-api' returning 503: QUOTA_EXCEEDED",
                 "timestamp": _T.format(minute=15), "resource": "cloudrun:checkout-api"},
                {"id": "c202", "source": "gcp-monitoring", "severity": "high",
                 "message": "Cloud Run concurrency at 100% of quota (800/800)",
                 "timestamp": _T.format(minute=14), "resource": "cloudrun:checkout-api"}],
            "logs": [
                f"{_T.format(minute=15)} ERROR cloudrun [checkout-api] 503 QUOTA_EXCEEDED: maximum concurrent instances reached, quota limit exceeded",
                f"{_T.format(minute=16)} WARN cloudrun [checkout-api] Scaling blocked: quota limit reached"],
            "changes": [
                {"id": "cc201", "type": "infra",
                 "description": "Flash sale campaign started, 5x expected traffic",
                 "timestamp": _T.format(minute=0), "author": "marketing",
                 "diff": "", "files": []}],
            "metrics": [
                {"timestamp": _T.format(minute=14), "value": 800,
                 "metric": "cloudrun_concurrent_instances",
                 "labels": {"service": "checkout-api"}},
                {"timestamp": _T.format(minute=14), "value": 800,
                 "metric": "cloudrun_quota_limit",
                 "labels": {"service": "checkout-api"}}],
            "runs": [], "past": [],
        }
    if fault == "latency_false_alarm":
        return {
            "alerts": [
                {"id": "c301", "source": "monitoring", "severity": "low",
                 "message": "Latency p99 briefly spiked to 1150ms (threshold 1000ms) for 9s",
                 "timestamp": _T.format(minute=5), "resource": "api:checkout"}],
            "logs": [
                f"{_T.format(minute=5)} WARN api [checkout] p99 latency 1150ms > 1000ms threshold (transient GC pause)"],
            "changes": [],
            "metrics": [
                {"timestamp": _T.format(minute=4), "value": 430,
                 "metric": "latency_p99_ms", "labels": {"service": "checkout"}},
                {"timestamp": _T.format(minute=5), "value": 1150,
                 "metric": "latency_p99_ms", "labels": {"service": "checkout"}},
                {"timestamp": _T.format(minute=6), "value": 460,
                 "metric": "latency_p99_ms", "labels": {"service": "checkout"}}],
            "runs": [], "past": [],
        }
    if fault == "iam_revoked_deploy_distraction":
        return {
            "alerts": [
                {"id": "c401", "source": "gcp-iam", "severity": "critical",
                 "message": "403 permission denied: IAM policy revoked storage.objects.get for service account etl-writer",
                 "timestamp": _T.format(minute=12), "resource": "gcs:warehouse-bucket"},
                {"id": "c402", "source": "dataproc", "severity": "high",
                 "message": "Pipeline warehouse_load failed: permission denied (403) on warehouse bucket",
                 "timestamp": _T.format(minute=13), "resource": "dataproc:warehouse_load"}],
            "logs": [
                f"{_T.format(minute=12)} ERROR gcs [etl-writer] 403 Forbidden: IAM policy permission revoked for service account, unauthorized",
                f"{_T.format(minute=13)} ERROR dataproc [warehouse_load] Step 'write_warehouse' failed: permission denied (403)"],
            "changes": [
                {"id": "cc401", "type": "deploy",
                 "description": "Deployed warehouse-loader v1.9.2 with logging changes",
                 "timestamp": _T.format(minute=10), "author": "ci",
                 "diff": "", "files": ["warehouse-loader/src/logging.py"]},
                {"id": "cc402", "type": "auth",
                 "description": "IAM policy change: revoked storage.objects.get permission from service account etl-writer during access review",
                 "timestamp": _T.format(minute=11), "author": "security-team",
                 "diff": "- roles/storage.objectViewer (etl-writer)",
                 "files": ["infra/iam/policies/warehouse.yaml"]}],
            "metrics": [{"timestamp": _T.format(minute=12), "value": 403,
                         "metric": "gcs_http_status",
                         "labels": {"service": "etl-writer"}}],
            "runs": [{"id": "cr401", "name": "warehouse_load", "status": "failed",
                      "started_at": _T.format(minute=12),
                      "finished_at": _T.format(minute=13),
                      "steps": [{"name": "write_warehouse", "status": "failed",
                                 "error": "403 permission denied"}],
                      "error": "IAM permission revoked"}],
            "past": [],
        }
    if fault == "data_quality_null_spike":
        return {
            "alerts": [
                {"id": "c501", "source": "data-quality", "severity": "critical",
                 "message": "Data quality check failed: null ratio 68% in orders partition, unexpected missing values",
                 "timestamp": _T.format(minute=20), "resource": "bigquery:orders"},
                {"id": "c502", "source": "dataproc", "severity": "high",
                 "message": "Pipeline orders_quality failed validation: duplicate keys and null customer_id spike",
                 "timestamp": _T.format(minute=21), "resource": "dataproc:orders_quality"}],
            "logs": [
                f"{_T.format(minute=20)} ERROR dataproc [orders_quality] Validation failed: source data null ratio 0.68, missing value anomaly in customer_id",
                f"{_T.format(minute=21)} ERROR dataproc [orders_quality] Duplicate keys detected in source partition, malformed records quarantined by check"],
            "changes": [
                {"id": "cc501", "type": "config",
                 "description": "Upstream source vendor changed export format without notice",
                 "timestamp": _T.format(minute=15), "author": "vendor",
                 "diff": "", "files": []}],
            "metrics": [
                {"timestamp": _T.format(minute=19), "value": 0.01,
                 "metric": "null_ratio", "labels": {"table": "orders"}},
                {"timestamp": _T.format(minute=20), "value": 0.68,
                 "metric": "null_ratio", "labels": {"table": "orders"}}],
            "runs": [{"id": "cr501", "name": "orders_quality", "status": "failed",
                      "started_at": _T.format(minute=20),
                      "finished_at": _T.format(minute=21),
                      "steps": [{"name": "validate", "status": "failed",
                                 "error": "null ratio 68%"}],
                      "error": "Data quality validation failed: null spike"}],
            "past": [],
        }
    raise ValueError(f"Unknown chaos fault: {fault}")


def generate_bundle(fault: str, base_dir: str) -> str:
    """Write the synthetic bundle for ``fault`` under ``base_dir``.

    Returns the bundle directory. Only whitelisted fault names are
    accepted, and writes stay inside ``base_dir``.
    """
    if fault not in FAULTS:
        raise ValueError(f"Unknown chaos fault: {fault}")
    data = _bundle(fault)
    bundle_dir = os.path.join(base_dir, f"chaos_{fault}")
    for sub in ("logs", "metrics", "changes", "pipeline", "past_incidents"):
        os.makedirs(os.path.join(bundle_dir, sub), exist_ok=True)
    with open(os.path.join(bundle_dir, "alerts.jsonl"), "w",
              encoding="utf-8") as handle:
        for alert in data["alerts"]:
            handle.write(json.dumps(alert) + "\n")
    with open(os.path.join(bundle_dir, "logs", "service.log"), "w",
              encoding="utf-8") as handle:
        handle.write("\n".join(data["logs"]) + "\n")
    with open(os.path.join(bundle_dir, "metrics", "service_metrics.json"),
              "w", encoding="utf-8") as handle:
        json.dump({"metrics": data["metrics"]}, handle, indent=2)
    with open(os.path.join(bundle_dir, "changes", "changes.json"), "w",
              encoding="utf-8") as handle:
        json.dump(data["changes"], handle, indent=2)
    with open(os.path.join(bundle_dir, "pipeline", "runs.json"), "w",
              encoding="utf-8") as handle:
        json.dump(data["runs"], handle, indent=2)
    with open(os.path.join(bundle_dir, "past_incidents", "history.json"),
              "w", encoding="utf-8") as handle:
        json.dump(data["past"], handle, indent=2)
    return bundle_dir
