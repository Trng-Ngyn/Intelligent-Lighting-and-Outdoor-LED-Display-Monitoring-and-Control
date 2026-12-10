"""Emit the deterministic W6 lab registry for the local Docker Staging.

The ESP32 firmware publishes to ``{category}/v1/{site}/{type}/{code}`` and is
provisioned with ``--site SITE_01 --device-type light --device-id LGT_NODE_001``.
This registry therefore registers exactly that MQTT identity so the ingestion
adapter can bind it to UUID tenant/site/asset rows without guessing.

The identifiers are synthetic lab values, never production identities. They do
not contain secrets and may be committed or regenerated at will.

Usage:
    python tools/staging/w6_registry.py --out generated/w6-registry.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import UUID, uuid5

TENANT_ID = "11111111-1111-4111-8111-111111111111"
SITE_ID = "22222222-2222-4222-8222-222222222222"
TENANT_CODE = "t1"
CLOUD_SITE = "s01"
GATEWAY_CODE = "gw-001"
FIELD_SITE = "SITE_01"
DEVICE_CODE = "LGT_NODE_001"

# Fixed namespace so every regeneration yields the same UUIDs.
NAMESPACE = UUID(TENANT_ID)


def asset(code: str, kind: str, model: str) -> dict:
    key = f"{FIELD_SITE}/{DEVICE_CODE}/{code}"
    return {
        "tenant_id": TENANT_ID,
        "site_id": SITE_ID,
        "asset_id": str(uuid5(NAMESPACE, key + "/asset")),
        "device_id": str(uuid5(NAMESPACE, key + "/device")),
        "location_id": str(uuid5(NAMESPACE, key + "/location")),
        "tenant_code": TENANT_CODE,
        "cloud_site": CLOUD_SITE,
        "gateway_code": GATEWAY_CODE,
        "field_site": FIELD_SITE,
        "device_code": code,
        "kind": kind,
        "model": model,
        "firmware": "6.0.0",
        # Firmware reports energy_wh -> energy_register_wh (counter semantics).
        "energy_mode": "counter",
        "location_name": "Sa ban W6 - " + code,
        "latitude": None,
        "longitude": None,
        "heartbeat_s": 30,
        "command_mode": "southbound",
        # Firmware sends a real epoch source_time after SNTP sync.
        "trust_legacy_clock": True,
        "is_demo": False,
    }


def registry() -> dict:
    return {
        "version": 1,
        "assets": [
            asset(DEVICE_CODE, "lighting", "ESP32-WROOM-32 W6 BH1750/Hall"),
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Emit the W6 local Staging registry.")
    parser.add_argument("--out", type=Path, help="write JSON here (default: stdout)")
    args = parser.parse_args()
    text = json.dumps(registry(), indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
