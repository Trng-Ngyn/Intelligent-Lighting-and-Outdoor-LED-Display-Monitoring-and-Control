from .schemas import SensorSample


def classify(sample: SensorSample) -> tuple[str | None, str, list[str]]:
    temperatures = (sample.driver_temp_c, sample.led_temp_c)
    if any(temp is not None and temp > 80 for temp in temperatures):
        return "F01", "Qua nhiet Driver/LED", [
            f"Driver={sample.driver_temp_c} C, LED={sample.led_temp_c} C, nguong 80 C"
        ]

    electrical_reasons = []
    if not 198 <= sample.voltage_v <= 242:
        electrical_reasons.append(f"Dien ap {sample.voltage_v:g} V ngoai dai 198-242 V")
    # Allow for floating point rounding at the exact deviation limits.
    if sample.current_baseline_a is not None:
        current_ratio = sample.current_a / sample.current_baseline_a
        if current_ratio > 1.25 + 1e-12:
            electrical_reasons.append(
                f"Dong {sample.current_a:g} A vuot 125% moc {sample.current_baseline_a:g} A"
            )
    if sample.power_baseline_w is not None:
        power_drift = abs(sample.power_w / sample.power_baseline_w - 1)
        if power_drift > 0.20 + 1e-12:
            electrical_reasons.append(
                f"Cong suat {sample.power_w:g} W lech tren 20% so voi "
                f"{sample.power_baseline_w:g} W"
            )
    if electrical_reasons:
        return "F02", "Bat thuong dien nang", electrical_reasons

    if sample.lumen_pct is not None and sample.lumen_pct < 80:
        return "F03", "Suy giam quang thong", [f"Lumen con {sample.lumen_pct:g}%"]

    if sample.display_sync_ok is False or (sample.sync_error_count or 0) > 0:
        return "F04", "Mat dong bo hien thi", [
            f"Display sync={sample.display_sync_ok}, Sync errors={sample.sync_error_count}"
        ]

    return None, "Normal", []
