"""Preflight and frame builder for the W6 ESP32 Staging provisioning.

The firmware is provisioned from the local Docker Staging PKI. This helper keeps
the operation repeatable and safe:

* ``--check`` performs a non-destructive preflight: it finds the single
  ``esp32-*`` identity, confirms the CA/cert/key and signing secret exist, checks
  PEM sizes against the firmware limits, derives the device key and prints only
  safe metadata. It does **not** need WiFi, so it can run before the board
  arrives.
* ``build`` writes the chunked provisioning frame **outside the repository**
  (refused if ``--out`` resolves inside the repo). WiFi SSID/password are
  mandatory because the firmware rejects empty credentials; they are supplied
  only when the board is in hand.

Nothing here prints the master secret, the device key, or PEM contents.

Examples:
    python tools/staging/w6_provision.py --check
    python tools/staging/w6_provision.py build \
        --wifi-ssid "<ssid>" --wifi-pass-file C:/secure/wifi.pass \
        --out C:/secure/w6-frame.txt
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from iot_protocol.signing import derive_device_key  # noqa: E402

STAGING = ROOT / ".staging"
MAX_PEM = 4096


def read_host() -> str:
    compose_env = STAGING / "compose.env"
    if compose_env.is_file():
        for line in compose_env.read_text(encoding="utf-8").splitlines():
            if line.startswith("STAGING_HOST="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("STAGING_HOST not found in .staging/compose.env; run bootstrap first")


def find_identity(explicit: str | None) -> Path:
    if explicit:
        directory = Path(explicit)
    else:
        matches = sorted((STAGING / "pki").glob("esp32-*"))
        if len(matches) != 1:
            raise SystemExit(
                f"expected exactly one esp32-* identity under {STAGING/'pki'}, "
                f"found {len(matches)}; pass --identity"
            )
        directory = matches[0]
    if not directory.is_dir():
        raise SystemExit(f"identity directory not found: {directory}")
    return directory


def resolve_inputs(args) -> dict:
    identity = find_identity(args.identity)
    files = {
        "ca": identity / "ca.crt",
        "cert": identity / "client.crt",
        "key": identity / "client.key",
        "secret": STAGING / "secrets" / "signing",
    }
    for label, path in files.items():
        if not path.is_file():
            raise SystemExit(f"missing {label}: {path}")
    for label in ("ca", "cert", "key"):
        size = files[label].stat().st_size
        if not 0 < size <= MAX_PEM:
            raise SystemExit(f"{label} PEM size {size} outside firmware limit {MAX_PEM}")
    secret = files["secret"].read_text(encoding="utf-8").strip()
    device_key = derive_device_key(secret, args.site, args.device_type, args.device_id)
    if len(device_key) != 32:
        raise SystemExit("derived device key is not 32 bytes")
    return {"identity": identity, "files": files, "host": args.host or read_host()}


def check(args) -> int:
    resolved = resolve_inputs(args)
    files = resolved["files"]
    print(
        "READY "
        f"site={args.site} device={args.device_id} type={args.device_type} "
        f"broker={resolved['host']}:{args.port} "
        f"identity={resolved['identity'].name} "
        f"ca_bytes={files['ca'].stat().st_size} "
        f"cert_bytes={files['cert'].stat().st_size} "
        f"key_bytes={files['key'].stat().st_size} "
        "device_key_len=32"
    )
    print("WiFi deferred: pass --wifi-ssid and --wifi-pass-file to build the frame when the board arrives.")
    print(
        "Build command: python tools/staging/w6_provision.py build "
        "--wifi-ssid <SSID> --wifi-pass-file <FILE> --out <OUTSIDE_REPO>"
    )
    return 0


def build(args) -> int:
    if not args.wifi_ssid or not args.wifi_pass_file:
        raise SystemExit("build requires --wifi-ssid and --wifi-pass-file (WiFi is mandatory)")
    if not Path(args.wifi_pass_file).is_file():
        raise SystemExit("--wifi-pass-file not found")
    if not args.out:
        raise SystemExit("build requires --out (must be outside the repository)")
    out = Path(args.out).resolve()
    if ROOT.resolve() in out.parents or out == ROOT.resolve():
        raise SystemExit("refusing to write the provisioning frame inside the repository")
    resolved = resolve_inputs(args)
    files = resolved["files"]
    command = [
        sys.executable, str(ROOT / "tools" / "provision.py"), "build",
        "--site", args.site,
        "--device-type", args.device_type,
        "--device-id", args.device_id,
        "--broker-host", resolved["host"],
        "--broker-port", str(args.port),
        "--ca-pem", str(files["ca"]),
        "--cert-pem", str(files["cert"]),
        "--key-pem", str(files["key"]),
        "--signing-secret-file", str(files["secret"]),
        "--wifi-ssid", args.wifi_ssid,
        "--wifi-pass-file", args.wifi_pass_file,
        "--out", str(out),
    ]
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode != 0:
        return result.returncode
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / "provision.py"), "show", "--in", str(out)],
        cwd=ROOT,
    ).returncode


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", default="SITE_01")
    parser.add_argument("--device-type", default="light")
    parser.add_argument("--device-id", default="LGT_NODE_001")
    parser.add_argument("--host", help="broker host (default: STAGING_HOST from compose.env)")
    parser.add_argument("--port", type=int, default=8883)
    parser.add_argument("--identity", help="path to .staging/pki/esp32-<uuid>")
    parser.add_argument("--check", action="store_true", help="preflight only, no frame")
    parser.add_argument("--wifi-ssid")
    parser.add_argument("--wifi-pass-file")
    parser.add_argument("--out", help="frame output path outside the repository")
    args = parser.parse_args(argv)
    return check(args) if args.check else build(args)


if __name__ == "__main__":
    raise SystemExit(main())
