#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开阳 W2 — 失败告警扫描 CLI。

用法:
    python tools/alert_scan.py            # 扫描并写 reports/alerts.jsonl
    python tools/alert_scan.py --check    # 有 critical 时 exit 1（watchdog 用）
    python tools/alert_scan.py --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaiyang.pipeline.alerting import (  # noqa: E402
    recent_alerts,
    record_alerts,
    scan,
    worst_severity,
)
from kaiyang.pipeline.topic_metrics import evaluate_thresholds, mei_yi_metrics  # noqa: E402

DB = ROOT / "kaiyang.db"
BRIEFS = ROOT / "reports" / "briefs"
ALERTS = ROOT / "reports" / "alerts.jsonl"
HEALTH_URL = "http://127.0.0.1:8721/health?quick=1"


def _service_ok(port: int = 8721) -> bool:
    try:
        import httpx
        r = httpx.get(f"http://127.0.0.1:{port}/health?quick=1", timeout=5)
        return r.status_code == 200
    except Exception:
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="开阳失败告警扫描")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--port", type=int, default=8721, help="服务端口（云端 v2 用 8722）")
    args = ap.parse_args()

    ok = _service_ok(args.port)
    alerts = scan(DB, BRIEFS, service_ok=ok)
    # W3: 专题阈值告警（美伊/霍尔木兹）
    try:
        alerts += evaluate_thresholds(mei_yi_metrics(DB))
    except Exception:
        pass
    added = record_alerts(alerts, ALERTS)
    payload = {
        "service_ok": ok,
        "alerts": alerts,
        "worst": worst_severity(alerts),
        "added": added,
        "recent_24h": len(recent_alerts(ALERTS, hours=24)),
        "log": str(ALERTS),
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[alert] service_ok={ok} worst={payload['worst']} new={added} recent24h={payload['recent_24h']}")
        for a in alerts:
            print(f"  - [{a['severity']}] {a['kind']}: {a['message']}")

    if args.check and payload["worst"] == "critical":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
