#!/usr/bin/env python3
"""Replay the W3 provisional F01-F04 rules against the bundled labeled CSV.

This checks deterministic rule/label consistency only. Because the CSV labels
were generated from the same provisional rules, the result is NOT independent
AI model accuracy and is NOT real Pilot validation.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVICE_DIR.parent
sys.path.insert(0, str(SERVICE_DIR))
from app.classifier import classify  # noqa: E402
from app.schemas import SensorSample  # noqa: E402


def as_float(row, key):
    value = row.get(key, "")
    return float(value) if value not in (None, "") else None


def main():
    parser_path = REPO_ROOT / "W3-ML_starter_project/W3-ML/data/labeled/pilot_50_led_labeled.csv"
    if not parser_path.is_file():
        raise SystemExit(f"W3 labeled CSV not found: {parser_path}")

    rows = 0
    correct = 0
    per_fault = defaultdict(lambda: {"support": 0, "correct": 0})
    mismatches = []
    with parser_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            sample = SensorSample(
                device_id=row["device_id"],
                ambient_temp_c=float(row["ambient_temp_c"]),
                driver_temp_c=float(row["driver_temp_c"]),
                led_temp_c=float(row["led_temp_c"]),
                voltage_v=float(row["voltage_v"]),
                current_a=float(row["current_a"]),
                power_w=float(row["power_w"]),
                lumen_pct=float(row["lumen_pct"]),
                display_sync_ok=row["display_sync_ok"].strip().lower() in ("1", "true", "yes"),
                sync_error_count=int(float(row["sync_error_count"])),
                current_baseline_a=as_float(row, "current_baseline_a"),
                power_baseline_w=as_float(row, "power_baseline_w"),
            )
            predicted = classify(sample)[0] or "NORMAL"
            truth = row.get("fault_code") or "NORMAL"
            rows += 1
            is_correct = predicted == truth
            correct += int(is_correct)
            per_fault[truth]["support"] += 1
            per_fault[truth]["correct"] += int(is_correct)
            if not is_correct and len(mismatches) < 20:
                mismatches.append({"device_id": row["device_id"], "truth": truth, "predicted": predicted})

    result = {
        "dataset": str(parser_path.relative_to(REPO_ROOT)),
        "rows": rows,
        "correct_primary_fault_code": correct,
        "mismatches": rows - correct,
        "primary_fault_code_rule_match_rate": correct / rows if rows else 0.0,
        "per_fault": dict(per_fault),
        "mismatch_examples": mismatches,
        "limitation": (
            "The bundled W3 CSV is synthetic and its rule-derived labels use the same provisional taxonomy. "
            "This is a reproducibility check, not independent AI model accuracy or real Pilot validation."
        ),
    }
    report_dir = REPO_ROOT / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    json_path = report_dir / "w6_rule_consistency.json"
    md_path = report_dir / "w6_rule_consistency.md"
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    md = [
        "# W6 – W3 rule consistency check", "",
        "> Synthetic rule replay only. This is not independent AI model accuracy or real Pilot validation.", "",
        f"- Rows: **{rows}**", f"- Primary-code matches: **{correct}**",
        f"- Mismatches: **{rows - correct}**",
        f"- Rule/label match rate: **{result['primary_fault_code_rule_match_rate']:.2%}**", "",
        "| Label | Support | Rule matches |", "|---|---:|---:|",
    ]
    for label, values in sorted(per_fault.items()):
        md.append(f"| {label} | {values['support']} | {values['correct']} |")
    md += ["", result["limitation"], ""]
    md_path.write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))
    print(f"Saved: {json_path} and {md_path}")


if __name__ == "__main__":
    main()
