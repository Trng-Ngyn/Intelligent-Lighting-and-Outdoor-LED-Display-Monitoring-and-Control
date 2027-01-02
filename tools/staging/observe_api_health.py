"""Week 09 Backend Observation & Zero-5xx API Audit Tool (AT 12 / Observation).

Verifies Core REST API stability during continuous operation alongside the Web
Operations Console and physical/simulated field devices:
  1. Checks `/health` (TimescaleDB + mTLS MQTT) and `/metrics` (`pccom_http_errors_5xx_total == 0`).
  2. Queries Prometheus (`increase(pccom_http_errors_5xx_total[window])`, `up`, `pccom_mqtt_connected`).
  3. Queries Loki container logs or scans exported API/Nginx log files for HTTP 5xx,
     `API_5XX`, `Unhandled API exception`, and unhandled Python tracebacks.
  4. Optionally verifies SEC 04 append-only audit hash chain (`/api/v1/audit-events/verify`).

Uses Python standard library only (zero external dependencies).
"""

from __future__ import annotations

import argparse
import json
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

_PROM_LINE_RE = re.compile(
    r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?|[+-]?Inf|NaN)$"
)
_API_5XX_MARKER_RE = re.compile(
    r"API_5XX\b.*?status=(?P<status>5\d{2}).*?path=(?P<path>\S+).*?correlation_id=(?P<cid>\S+)"
)
_HTTP_ACCESS_5XX_RE = re.compile(
    r'HTTP/(?:1\.[01]|2(?:\.0)?)"?\s+(?P<status>5\d{2})(?:\s|$)'
)
_UVICORN_DASH_5XX_RE = re.compile(r"\s-\s(?P<status>5\d{2})\s+[A-Za-z]")
_TRACEBACK_RE = re.compile(r"(?:Traceback \(most recent call last\):|Unhandled API exception)")
_SECRET_REDACT_RE = re.compile(
    r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]+|((?:password|secret|token|mfa_code|mfaCode)\s*[:=]\s*[\"']?)([^\"'\s,&}]+)"
)
_WINDOW_RE = re.compile(r"^\d+[smhdw]$")


def redact_line(line: str) -> str:
    """Redact potential credentials or bearer tokens before saving log samples to evidence."""
    def _replace(match: re.Match[str]) -> str:
        if match.group(1):
            return match.group(1) + "[REDACTED]"
        return (match.group(2) or "") + "[REDACTED]"

    return _SECRET_REDACT_RE.sub(_replace, line.strip())[:300]


def parse_prometheus_text(text: str) -> dict[str, float]:
    """Parse Prometheus text exposition lines into metric_key -> float value."""
    metrics: dict[str, float] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _PROM_LINE_RE.match(line)
        if not match:
            continue
        name, labels, raw_value = match.group(1), match.group(2) or "", match.group(3)
        try:
            value = float(raw_value)
        except ValueError:
            continue
        key = f"{name}{labels}" if labels else name
        metrics[key] = value
    return metrics


def analyze_api_logs(lines: Iterable[str], *, max_samples: int = 50) -> dict[str, Any]:
    """Scan API / Nginx / Uvicorn log lines and count 5xx responses and unhandled exceptions."""
    total_lines = 0
    errors_5xx = 0
    errors_500 = 0
    errors_502_504 = 0
    errors_503 = 0
    traceback_count = 0
    correlation_ids: list[str] = []
    samples: list[dict[str, Any]] = []

    for line_no, raw in enumerate(lines, start=1):
        total_lines += 1
        line = raw.rstrip("\r\n")
        if not line:
            continue

        matched_status: int | None = None
        matched_cid: str | None = None
        matched_path: str | None = None
        kind: str | None = None

        marker = _API_5XX_MARKER_RE.search(line)
        if marker:
            matched_status = int(marker.group("status"))
            matched_path = marker.group("path")
            matched_cid = marker.group("cid")
            kind = "api_5xx"
        else:
            acc = _HTTP_ACCESS_5XX_RE.search(line) or _UVICORN_DASH_5XX_RE.search(line)
            if acc:
                matched_status = int(acc.group("status"))
                kind = "http_access_5xx"
            elif _TRACEBACK_RE.search(line):
                traceback_count += 1
                kind = "unhandled_traceback"

        if matched_status is not None:
            errors_5xx += 1
            if matched_status == 500:
                errors_500 += 1
            elif matched_status == 503:
                errors_503 += 1
            elif matched_status in (502, 504):
                errors_502_504 += 1
            if matched_cid and matched_cid not in correlation_ids:
                correlation_ids.append(matched_cid)

        if kind is not None and len(samples) < max_samples:
            samples.append({
                "line": line_no,
                "kind": kind,
                "status": matched_status,
                "path": matched_path,
                "correlation_id": matched_cid,
                "excerpt": redact_line(line),
            })

    return {
        "total_lines": total_lines,
        "errors_5xx": errors_5xx,
        "errors_500": errors_500,
        "errors_503": errors_503,
        "errors_502_504": errors_502_504,
        "traceback_count": traceback_count,
        "correlation_ids": correlation_ids,
        "zero_5xx": errors_5xx == 0 and traceback_count == 0,
        "samples": samples,
    }


def _ssl_context(ca_file: str | None, insecure: bool) -> ssl.SSLContext | None:
    if insecure:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    if ca_file:
        return ssl.create_default_context(cafile=ca_file)
    return None


def _http_get(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
    context: ssl.SSLContext | None = None,
) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
        return int(resp.status), resp.read().decode("utf-8", errors="replace")


def check_live_api(
    api_url: str,
    *,
    timeout: float = 10.0,
    context: ssl.SSLContext | None = None,
    check_metrics: bool = True,
) -> dict[str, Any]:
    base = api_url.rstrip("/")
    result: dict[str, Any] = {"api_url": base, "health": None, "metrics": None, "ok": True, "issues": []}
    try:
        status, body = _http_get(f"{base}/health", timeout=timeout, context=context)
        parsed = json.loads(body) if body.strip().startswith("{") else {"raw": body.strip()}
        result["health"] = {"status_code": status, "payload": parsed}
        if status != 200:
            result["ok"] = False
            result["issues"].append(f"/health returned HTTP {status}")
        if isinstance(parsed, dict) and "database" in parsed:
            if parsed.get("database") != "ok":
                result["ok"] = False
                result["issues"].append(f"Database unhealthy: {parsed.get('database')}")
            if parsed.get("mqtt") is not True:
                result["ok"] = False
                result["issues"].append("MQTT dispatcher disconnected (/health mqtt=false)")
    except Exception as exc:
        result["ok"] = False
        result["issues"].append(f"/health check failed: {exc}")

    if check_metrics:
        try:
            status, body = _http_get(f"{base}/metrics", timeout=timeout, context=context)
            parsed_m = parse_prometheus_text(body)
            result["metrics"] = {"status_code": status, "values": parsed_m}
            if status != 200:
                result["ok"] = False
                result["issues"].append(f"/metrics returned HTTP {status}")
            errors_5xx = parsed_m.get("pccom_http_errors_5xx_total")
            if errors_5xx is not None and errors_5xx > 0:
                result["ok"] = False
                result["issues"].append(f"pccom_http_errors_5xx_total={int(errors_5xx)} (> 0)")
            if parsed_m.get("pccom_db_connected") == 0.0:
                result["ok"] = False
                result["issues"].append("pccom_db_connected=0")
            if parsed_m.get("pccom_mqtt_connected") == 0.0:
                result["ok"] = False
                result["issues"].append("pccom_mqtt_connected=0")
        except Exception as exc:
            result["ok"] = False
            result["issues"].append(f"/metrics check failed: {exc}")
    return result


def check_prometheus(
    prom_url: str,
    *,
    window: str = "24h",
    timeout: float = 10.0,
) -> dict[str, Any]:
    if not _WINDOW_RE.match(window):
        raise ValueError(f"Invalid Prometheus window: {window!r}")
    base = prom_url.rstrip("/")
    queries = {
        "api_up": 'up{job="pccom-api"}',
        "mqtt_connected": "pccom_mqtt_connected",
        "http_5xx_total": "pccom_http_errors_5xx_total",
        "http_5xx_increase": f"increase(pccom_http_errors_5xx_total[{window}])",
        "dlq_total": "pccom_dlq_total",
    }
    values: dict[str, float | None] = {}
    issues: list[str] = []
    for key, expr in queries.items():
        try:
            qs = urllib.parse.urlencode({"query": expr})
            _, body = _http_get(f"{base}/api/v1/query?{qs}", timeout=timeout)
            payload = json.loads(body)
            series = payload.get("data", {}).get("result") or []
            values[key] = float(series[0]["value"][1]) if series else None
        except Exception as exc:
            values[key] = None
            issues.append(f"Prometheus query '{key}' failed: {exc}")

    if values.get("api_up") != 1.0:
        issues.append(f"Prometheus api_up={values.get('api_up')} (expected 1.0)")
    if values.get("mqtt_connected") is not None and values["mqtt_connected"] != 1.0:
        issues.append(f"Prometheus mqtt_connected={values['mqtt_connected']} (expected 1.0)")
    if (values.get("http_5xx_total") or 0.0) > 0.0:
        issues.append(f"Prometheus pccom_http_errors_5xx_total={values['http_5xx_total']}")
    if (values.get("http_5xx_increase") or 0.0) > 0.0:
        issues.append(f"Prometheus 5xx increase over {window}={values['http_5xx_increase']}")

    return {"prom_url": base, "window": window, "values": values, "ok": not issues, "issues": issues}


def check_loki_5xx(
    loki_url: str,
    *,
    container: str = "pccom-staging-api-1",
    window: str = "24h",
    timeout: float = 10.0,
) -> dict[str, Any]:
    if not _WINDOW_RE.match(window):
        raise ValueError(f"Invalid Loki window: {window!r}")
    base = loki_url.rstrip("/")
    expr = (
        f'sum(count_over_time({{container="{container}"}} '
        f'|~ "(API_5XX|Unhandled API exception|Traceback|HTTP/1\\\\.[01]\\" 5[0-9]{{2}})"[{window}]))'
    )
    issues: list[str] = []
    count = 0.0
    try:
        qs = urllib.parse.urlencode({"query": expr})
        _, body = _http_get(f"{base}/loki/api/v1/query?{qs}", timeout=timeout)
        payload = json.loads(body)
        series = payload.get("data", {}).get("result") or []
        count = float(series[0]["value"][1]) if series else 0.0
        if count > 0.0:
            issues.append(f"Loki matched {int(count)} 5xx/traceback log entries in {container} over {window}")
    except Exception as exc:
        issues.append(f"Loki query failed: {exc}")
    return {
        "loki_url": base,
        "container": container,
        "window": window,
        "matched_5xx_lines": int(count),
        "ok": not issues,
        "issues": issues,
    }


def check_audit_chain(
    api_url: str,
    *,
    tenant_id: str,
    token: str,
    timeout: float = 10.0,
    context: ssl.SSLContext | None = None,
) -> dict[str, Any]:
    base = api_url.rstrip("/")
    headers = {"Authorization": f"Bearer {token.strip()}", "X-Tenant-Id": tenant_id}
    try:
        status, body = _http_get(
            f"{base}/api/v1/audit-events/verify",
            headers=headers,
            timeout=timeout,
            context=context,
        )
        payload = json.loads(body)
        valid = status == 200 and payload.get("valid") is True
        return {
            "status_code": status,
            "valid": valid,
            "checked_events": payload.get("checked_events"),
            "total_chain_events": payload.get("total_chain_events"),
            "head_hash": payload.get("head_hash"),
            "ok": valid,
            "issues": [] if valid else [f"Audit chain verification failed: {payload}"],
        }
    except Exception as exc:
        return {"ok": False, "valid": False, "issues": [f"Audit verify failed: {exc}"]}


def render_markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "# PCCOM Core REST API — Observation Health & Zero-5xx Audit",
        "",
        f"- **Timestamp (UTC):** `{report['timestamp_utc']}`",
        f"- **Overall Status:** **{report['overall_status']}**",
        f"- **Zero-5xx Criterion:** **{'PASS (0 errors 5xx)' if report['zero_5xx_pass'] else 'FAIL'}**",
        "",
        "## Summary of Checks",
        "",
        "| Check | Status | Details |",
        "| :--- | :---: | :--- |",
    ]
    for name, section in report["checks"].items():
        ok = section.get("ok", False)
        issues = section.get("issues") or []
        detail = "OK" if ok and not issues else "; ".join(issues)
        if name == "log_files" and ok:
            detail = f"{section['total_lines']} lines scanned, 0 5xx / tracebacks"
        elif name == "metrics_file" and ok:
            vals = section.get("values") or {}
            detail = (
                f"requests={int(vals.get('pccom_http_requests_total', 0))}, "
                f"5xx={int(vals.get('pccom_http_errors_5xx_total', 0))}, "
                f"mqtt={int(vals.get('pccom_mqtt_connected', 0))}"
            )
        lines.append(f"| `{name}` | {'PASS' if ok else 'FAIL'} | {detail} |")

    if report["issues"]:
        lines.extend(["", "## Issues Detected", ""])
        for item in report["issues"]:
            lines.append(f"- {item}")
    else:
        lines.extend(["", "## Issues Detected", "", "- None (0 HTTP 5xx errors observed)."])
    lines.append("")
    return "\n".join(lines)


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    ctx = _ssl_context(args.ca_file, args.insecure)
    checks: dict[str, Any] = {}
    issues: list[str] = []
    zero_5xx_pass = True

    if args.api_url:
        res = check_live_api(
            args.api_url,
            timeout=args.timeout,
            context=ctx,
            check_metrics=not args.skip_metrics,
        )
        checks["live_api"] = res
        issues.extend(res["issues"])
        metrics_vals = (res.get("metrics") or {}).get("values") or {}
        if (metrics_vals.get("pccom_http_errors_5xx_total") or 0.0) > 0.0:
            zero_5xx_pass = False

    if args.prom_url:
        res = check_prometheus(args.prom_url, window=args.window, timeout=args.timeout)
        checks["prometheus"] = res
        issues.extend(res["issues"])
        vals = res.get("values") or {}
        if (vals.get("http_5xx_total") or 0.0) > 0.0 or (vals.get("http_5xx_increase") or 0.0) > 0.0:
            zero_5xx_pass = False

    if args.loki_url:
        res = check_loki_5xx(
            args.loki_url,
            container=args.container,
            window=args.window,
            timeout=args.timeout,
        )
        checks["loki"] = res
        issues.extend(res["issues"])
        if res.get("matched_5xx_lines", 0) > 0:
            zero_5xx_pass = False

    if args.metrics_file:
        text = Path(args.metrics_file).read_text(encoding="utf-8")
        vals = parse_prometheus_text(text)
        m_issues: list[str] = []
        if (vals.get("pccom_http_errors_5xx_total") or 0.0) > 0.0:
            m_issues.append(f"pccom_http_errors_5xx_total={int(vals['pccom_http_errors_5xx_total'])} (> 0)")
            zero_5xx_pass = False
        if vals.get("pccom_db_connected") == 0.0:
            m_issues.append("pccom_db_connected=0")
        if vals.get("pccom_mqtt_connected") == 0.0:
            m_issues.append("pccom_mqtt_connected=0")
        checks["metrics_file"] = {
            "path": str(args.metrics_file),
            "values": vals,
            "ok": not m_issues,
            "issues": m_issues,
        }
        issues.extend(m_issues)

    if args.log_file:
        all_lines: list[str] = []
        for path in args.log_file:
            all_lines.extend(Path(path).read_text(encoding="utf-8", errors="replace").splitlines())
        log_summary = analyze_api_logs(all_lines)
        log_issues: list[str] = []
        if log_summary["errors_5xx"] > 0:
            log_issues.append(
                f"Detected {log_summary['errors_5xx']} HTTP 5xx entries in log files "
                f"(500={log_summary['errors_500']}, 503={log_summary['errors_503']}, 502/504={log_summary['errors_502_504']})"
            )
            zero_5xx_pass = False
        if log_summary["traceback_count"] > 0:
            log_issues.append(f"Detected {log_summary['traceback_count']} unhandled traceback entries in log files")
            zero_5xx_pass = False
        checks["log_files"] = {
            **log_summary,
            "files": [str(p) for p in args.log_file],
            "ok": not log_issues,
            "issues": log_issues,
        }
        issues.extend(log_issues)

    if args.audit_tenant_id and args.audit_token_file:
        if not args.api_url:
            raise ValueError("--api-url is required when verifying SEC 04 audit chain")
        token = Path(args.audit_token_file).read_text(encoding="utf-8").strip()
        res = check_audit_chain(
            args.api_url,
            tenant_id=args.audit_tenant_id,
            token=token,
            timeout=args.timeout,
            context=ctx,
        )
        checks["audit_chain"] = res
        issues.extend(res["issues"])

    if not checks:
        raise ValueError("Specify at least one source (--api-url, --prom-url, --loki-url, --metrics-file, or --log-file)")

    overall_ok = zero_5xx_pass and all(c.get("ok", False) for c in checks.values())
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": "PASS" if overall_ok else "FAIL",
        "zero_5xx_pass": zero_5xx_pass,
        "checks": checks,
        "issues": issues,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", help="Core API base URL (e.g. http://127.0.0.1:8000 or https://127.0.0.1:18443)")
    parser.add_argument("--skip-metrics", action="store_true", help="Skip /metrics check (use when probing through Nginx HTTPS only)")
    parser.add_argument("--prom-url", help="Prometheus base URL (e.g. http://127.0.0.1:9090)")
    parser.add_argument("--loki-url", help="Loki base URL (e.g. http://127.0.0.1:3100)")
    parser.add_argument("--container", default="pccom-staging-api-1", help="Docker container label in Loki")
    parser.add_argument("--window", default="24h", help="Prometheus/Loki lookback window (e.g. 24h, 7d)")
    parser.add_argument("--metrics-file", type=Path, help="Offline Prometheus /metrics snapshot file")
    parser.add_argument("--log-file", type=Path, action="append", help="Offline API/Nginx log file to audit (repeatable)")
    parser.add_argument("--audit-tenant-id", help="Tenant UUID for optional SEC 04 /audit-events/verify check")
    parser.add_argument("--audit-token-file", type=Path, help="Path to file containing AUDITOR/ADMIN Bearer JWT (avoid CLI arg leaks)")
    parser.add_argument("--ca-file", help="Custom CA bundle for internal Staging HTTPS TLS verification")
    parser.add_argument("--insecure", action="store_true", help="Disable TLS certificate verification (local tunnel only)")
    parser.add_argument("--timeout", type=float, default=10.0, help="HTTP request timeout in seconds")
    parser.add_argument("--out-json", type=Path, help="Write structured JSON evidence report to path")
    parser.add_argument("--out-md", type=Path, help="Write Markdown summary report to path")
    args = parser.parse_args(argv)

    try:
        report = build_report(args)
    except Exception as exc:
        print(f"Observation audit error: {exc}", file=sys.stderr)
        return 2

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(render_markdown_report(report), encoding="utf-8")

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
