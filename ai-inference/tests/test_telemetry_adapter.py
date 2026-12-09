import hashlib
import hmac
import json
import time
import pytest

from scripts.telemetry_adapter import (
    FeatureContractError, build_registry_map, extract_ai_sample, parse_telemetry_topic, verify_mqtt_message,
)


def envelope(features=None):
    metrics = {}
    if features is not None:
        metrics["ai_features_v1"] = features
    return {"schema_version": 1, "message_type": "telemetry.led", "site_id": "SITE_01",
            "device_id": "DSP_LED_001", "message_id": "w3-sim-0001",
            "source_time": "2026-12-04T10:00:00Z", "metrics": metrics}


def valid_features():
    return {"contract_version": "1.0.0", "ambient_temp_c": 30, "driver_temp_c": 45,
            "led_temp_c": 50, "voltage_v": 220, "current_a": 0.2, "power_w": 40,
            "lumen_pct": 95, "display_sync_ok": True, "sync_error_count": 0,
            "current_baseline_a": 0.2, "power_baseline_w": 40}


def test_explicit_features_are_mapped_without_guessing():
    registry = build_registry_map({"assets": [{
        "kind": "led", "field_site": "SITE_01", "device_code": "DSP_LED_001",
        "tenant_id": "tenant-uuid", "site_id": "site-uuid", "asset_id": "asset-uuid", "device_id": "device-uuid"
    }]})
    data = envelope(valid_features())
    data.update({"tenant_id": "tenant-uuid", "site_id": "site-uuid", "asset_id": "asset-uuid", "device_id": "device-uuid"})
    mapped = extract_ai_sample("telemetry/v1/SITE_01/led_display/DSP_LED_001", data, registry)
    sample, identity = mapped
    assert sample["driver_temp_c"] == 45
    assert sample["device_id"] == "DSP_LED_001"
    assert identity["device_type"] == "led_display"


def test_missing_extension_is_skipped_not_guessed():
    registry = build_registry_map({"assets": [{
        "kind": "led", "field_site": "SITE_01", "device_code": "DSP_LED_001",
        "tenant_id": "tenant-uuid", "site_id": "site-uuid", "asset_id": "asset-uuid", "device_id": "device-uuid"
    }]})
    data = envelope()
    data.update({"tenant_id": "tenant-uuid", "site_id": "site-uuid", "asset_id": "asset-uuid", "device_id": "device-uuid"})
    assert extract_ai_sample("telemetry/v1/SITE_01/led_display/DSP_LED_001", data, registry) is None


def test_missing_required_feature_is_rejected():
    features = valid_features(); features.pop("driver_temp_c")
    with pytest.raises(FeatureContractError):
        extract_ai_sample("telemetry/v1/SITE_01/led_display/DSP_LED_001", envelope(features))


def test_topic_identity_mismatch_is_rejected():
    bad = envelope(valid_features()); bad["device_id"] = "OTHER"
    with pytest.raises(FeatureContractError):
        extract_ai_sample("telemetry/v1/SITE_01/led_display/DSP_LED_001", bad)


def test_signed_mqtt_message_verifies():
    secret = b"test-master-secret"
    topic = "telemetry/v1/SITE_01/led_display/DSP_LED_001"
    cid = "sample-correlation"; ts = int(time.time() * 1000); payload = b"{}"
    device_key = hmac.new(secret, b"SITE_01/led_display/DSP_LED_001", hashlib.sha256).digest()
    canonical = b"\n".join([b"v1", topic.encode(), cid.encode(), str(ts).encode(), payload])
    sig = hmac.new(device_key, canonical, hashlib.sha256).hexdigest()
    assert verify_mqtt_message(device_key, topic, payload, [("correlation_id", cid), ("ts_ms", str(ts)), ("signature", sig)]) == cid


def test_registry_mapping_rejects_payload_uuid_mismatch():
    registry = build_registry_map({"assets": [{
        "kind": "lighting", "field_site": "SITE_01", "device_code": "LGT_001",
        "tenant_id": "tenant-uuid", "site_id": "site-uuid", "asset_id": "asset-uuid", "device_id": "device-uuid"
    }]})
    data = envelope(valid_features())
    data["message_type"] = "telemetry.lighting"
    data.update({"tenant_id": "tenant-uuid", "site_id": "wrong-site", "asset_id": "asset-uuid", "device_id": "device-uuid"})
    with pytest.raises(FeatureContractError, match="site_id"):
        extract_ai_sample("telemetry/v1/SITE_01/light/LGT_001", data, registry)
