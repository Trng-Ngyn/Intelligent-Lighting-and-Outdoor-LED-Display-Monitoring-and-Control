def classify(sample):
    """Classify the primary F01-F04 code using the W3-ML draft taxonomy.

    F02 has no absolute threshold in the taxonomy. It therefore requires at
    least one positive per-device baseline (current or power); no global
    current threshold is guessed.
    """
    reasons = []
    code = None
    name = "Normal"

    # F01: Driver or LED temperature above 80 C.
    if sample.driver_temp_c > 80 or sample.led_temp_c > 80:
        code = "F01"
        name = "Qua nhiet Driver/LED"
        reasons.append(
            f"Driver={sample.driver_temp_c}°C, "
            f"LED={sample.led_temp_c}°C, vuot nguong 80°C"
        )

    # F02: current surge > 1.25x baseline OR power drift > 20%.
    # These are provisional W3 simulation rules, not approved live limits.
    else:
        current_surge = (
            sample.current_baseline_a is not None
            and sample.current_a > 1.25 * sample.current_baseline_a
        )
        power_drift = (
            sample.power_baseline_w is not None
            and abs(sample.power_w - sample.power_baseline_w)
                / sample.power_baseline_w > 0.20
        )
        if current_surge or power_drift:
            code = "F02"
            name = "Bat thuong dien nang"
            if current_surge:
                reasons.append(
                    f"Current={sample.current_a}A vuot 1.25x baseline "
                    f"{sample.current_baseline_a}A"
                )
            if power_drift:
                drift_pct = (
                    abs(sample.power_w - sample.power_baseline_w)
                    / sample.power_baseline_w * 100
                )
                reasons.append(
                    f"Power drift={drift_pct:.1f}% so voi baseline "
                    f"{sample.power_baseline_w}W"
                )

    # F03: lumen degradation below provisional 80% threshold.
    if code is None and sample.lumen_pct < 80:
        code = "F03"
        name = "Suy giam quang thong"
        reasons.append(f"Lumen con {sample.lumen_pct}%")

    # F04: display sync failure or at least one sync error.
    if code is None and (
        not sample.display_sync_ok or sample.sync_error_count > 0
    ):
        code = "F04"
        name = "Mat dong bo hien thi"
        reasons.append(
            f"Display sync={sample.display_sync_ok}, "
            f"Sync errors={sample.sync_error_count}"
        )

    return code, name, reasons
