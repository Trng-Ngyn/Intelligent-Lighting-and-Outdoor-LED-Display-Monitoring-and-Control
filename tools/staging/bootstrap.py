"""Generate local-only secrets, Internal PKI and ACL. Never overwrite a live PKI."""

import argparse
import base64
import ipaddress
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from ingestion.registry import validate_registry  # noqa: E402
from ingestion.fixtures import demo_registry  # noqa: E402


def run(*args):
    subprocess.run(["openssl", *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def certificate(directory, identity, host=None, server=False):
    ca = directory / "ca"
    folder = directory / "pki" / identity
    folder.mkdir(mode=0o755)
    run("req", "-new", "-newkey", "rsa:2048", "-nodes", "-sha256", "-subj", "/CN=" + identity,
        "-keyout", str(folder / "client.key"), "-out", str(folder / "request.csr"))
    extensions = "basicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\n"
    extensions += "extendedKeyUsage=" + ("serverAuth" if server else "clientAuth") + "\n"
    if server:
        try:
            ipaddress.ip_address(host)
            target = "IP:" + host
        except ValueError:
            target = "DNS:" + host
        extensions += "subjectAltName=DNS:mosquitto,DNS:localhost,IP:127.0.0.1," + target + "\n"
    ext = folder / "extensions.cnf"
    ext.write_text(extensions)
    run("x509", "-req", "-in", str(folder / "request.csr"), "-CA", str(ca / "ca.crt"),
        "-CAkey", str(ca / "ca.key"), "-set_serial", str(secrets.randbits(128)), "-days", "365", "-sha256",
        "-extfile", str(ext), "-out", str(folder / "client.crt"))
    (folder / "ca.crt").write_bytes((ca / "ca.crt").read_bytes())
    (folder / "request.csr").unlink()
    ext.unlink()
    for p in folder.iterdir():
        os.chmod(p, 0o444)


def write_secret(secrets_dir, name, generator=None):
    target = secrets_dir / name
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    except FileExistsError:
        if not target.is_file() or not target.read_text().strip():
            raise ValueError(f"Invalid existing Staging secret: {name}")
        return
    with os.fdopen(fd, "w") as handle:
        handle.write(generator() if generator else secrets.token_urlsafe(36))
    target.chmod(0o444)


def generate_totp_base32():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


AI_USER = "svc-ai-inference"
AI_RULES = ("topic read telemetry/v1/+/+/+", "topic write alerts/v1/+/+/+")
WEB_ALERT_RULE = "topic read alerts/v1/+/+/+"
WEB_LED_RESULT_RULES = (
    "topic read commands/v1/+/led_display/+/content/result",
    "topic read commands/v1/+/led_display/+/emergency/result",
)


def upgrade_w6(directory):
    """Provision new W6 runtime inputs using the existing Staging CA and ACL."""
    for path in ("registry.json", "compose.env", "acl", "ca/ca.crt", "ca/ca.key", "secrets/signing"):
        if not (directory / path).is_file():
            raise ValueError(f"Expected an existing Staging runtime with {path}")
    acl_path = directory / "acl"
    acl = acl_path.read_text().splitlines()
    if "user svc-web-gateway" not in acl:
        raise ValueError("Staging ACL is missing user svc-web-gateway")

    current_user = None
    user_rules = {}
    for line in acl:
        if line.startswith("user "):
            current_user = line.removeprefix("user ")
            user_rules.setdefault(current_user, set())
        elif current_user and line.startswith("topic "):
            user_rules[current_user].add(line)
    for username, rules in ((AI_USER, AI_RULES), ("svc-web-gateway", (WEB_ALERT_RULE,))):
        missing = [rule for rule in rules if rule not in user_rules.get(username, set())]
        if not missing:
            continue
        marker = f"user {username}"
        if marker in acl:
            insert = acl.index(marker) + 1
            acl[insert:insert] = missing
        else:
            acl.extend(("", marker, *missing))

    write_secret(directory / "secrets", "db_ai")
    target = directory / "pki" / AI_USER
    cert_files = ("ca.crt", "client.crt", "client.key")
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=directory) as work:
            work = Path(work)
            (work / "pki").mkdir()
            (work / "ca").symlink_to(directory.resolve() / "ca", target_is_directory=True)
            certificate(work, AI_USER)
            shutil.move(work / "pki" / AI_USER, target)
    if not all((target / name).is_file() for name in cert_files):
        raise ValueError("Existing AI client certificate directory is incomplete")
    if acl != acl_path.read_text().splitlines():
        staged = directory / "acl.w6-update"
        with staged.open("x") as handle:
            handle.write("\n".join(acl) + "\n")
        staged.chmod(0o444)
        staged.replace(acl_path)
    print("Provisioned W6 Staging runtime inputs in " + str(directory))


def upgrade_w7(directory):
    """Provision W7 LED workflow, emergency override ACLs, and MFA TOTP secret."""
    for path in ("registry.json", "compose.env", "acl", "secrets/signing"):
        if not (directory / path).is_file():
            raise ValueError(f"Expected an existing Staging runtime with {path}")
    registry = json.loads((directory / "registry.json").read_text())
    acl_path = directory / "acl"
    acl = acl_path.read_text().splitlines()
    if "user svc-web-gateway" not in acl:
        raise ValueError("Staging ACL is missing user svc-web-gateway")

    current_user = None
    user_rules = {}
    for line in acl:
        if line.startswith("user "):
            current_user = line.removeprefix("user ")
            user_rules.setdefault(current_user, set())
        elif current_user and line.startswith("topic "):
            user_rules[current_user].add(line)

    additions = {"svc-web-gateway": list(WEB_LED_RESULT_RULES)}
    for a in registry["assets"]:
        north = "pccom/v1/" + a["tenant_code"] + "/" + a["cloud_site"] + "/" + a["gateway_code"]
        additions["svc-web-gateway"].append("topic write " + north + "/cmd")
        gw_id = "gateway-" + hashlib.sha256((a["tenant_code"] + "/" + a["cloud_site"] + "/" + a["gateway_code"]).encode()).hexdigest()[:24]
        additions.setdefault(gw_id, []).append("topic read " + north + "/cmd")
        if a["kind"] == "led":
            base = a["field_site"] + "/led_display/" + a["device_code"]
            additions["svc-web-gateway"].extend([
                "topic write commands/v1/" + base + "/content",
                "topic write commands/v1/" + base + "/emergency",
            ])
            dev_id = "esp32-" + a["device_id"]
            additions.setdefault(dev_id, []).extend([
                "topic read commands/v1/" + base + "/content",
                "topic write commands/v1/" + base + "/content/result",
                "topic read commands/v1/" + base + "/emergency",
                "topic write commands/v1/" + base + "/emergency/result",
            ])

    for username, rules in additions.items():
        missing = [r for r in dict.fromkeys(rules) if r not in user_rules.get(username, set())]
        if not missing:
            continue
        marker = f"user {username}"
        if marker in acl:
            insert = acl.index(marker) + 1
            acl[insert:insert] = missing
        else:
            acl.extend(("", marker, *missing))

    write_secret(directory / "secrets", "mfa_totp", generator=generate_totp_base32)
    if acl != acl_path.read_text().splitlines():
        staged = directory / "acl.w7-update"
        with staged.open("x") as handle:
            handle.write("\n".join(acl) + "\n")
        staged.chmod(0o444)
        staged.replace(acl_path)
    print("Provisioned W7 Staging runtime inputs in " + str(directory))


def generate(host, registry, directory, demo=False):
    validate_registry(registry)
    if directory.exists():
        raise ValueError("Runtime directory already exists; refusing to rotate secrets or delete database data")
    if not host or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-:" for c in host):
        raise ValueError("Use a bare hostname or IP address, without scheme/port")
    directory.mkdir(mode=0o700, parents=True)
    os.chmod(directory, 0o700)
    for child in ("pki", "ca", "secrets"):
        (directory / child).mkdir(mode=0o700)
    (directory / "registry.json").write_text(json.dumps(registry, indent=2))
    for name in ("db_admin", "db_api", "db_ingestion", "db_ai", "jwt", "operator_password", "signing", "grafana_password"):
        write_secret(directory / "secrets", name)
    write_secret(directory / "secrets", "mfa_totp", generator=generate_totp_base32)
    ca = directory / "ca"
    run("req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "3650", "-sha256",
        "-subj", "/CN=PCCOM Staging Internal CA", "-keyout", str(ca / "ca.key"), "-out", str(ca / "ca.crt"),
        "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    os.chmod(ca / "ca.key", 0o600)


    certificate(directory, "server", host, server=True)
    for identity in ("svc-ingestion", "svc-web-gateway", "svc-health", "svc-ai-inference", "svc-adaptive"):
        certificate(directory, identity)
    acl = [
        "user svc-ingestion", "topic read telemetry/v1/#", "topic read pccom/lighting/+/+/telemetry",
        "topic read pccom/v1/+/+/+/telemetry", "topic write dlq/v1/telemetry", "",
        f"user {AI_USER}", *AI_RULES, "",
        "user svc-health", "topic readwrite staging/health", "",
        # Adaptive Lighting: consumes signed vehicle alerts/status, publishes DIM commands.
        "user svc-adaptive", "topic read alerts/v1/+/+/+", "topic read status/v1/+/+/+",
        "topic write commands/v1/+/+/+/dim", "topic read commands/v1/+/+/+/dim/result", "",
        "user svc-web-gateway", "topic read commands/v1/+/+/+/dim/result",
        *WEB_LED_RESULT_RULES,
        "topic read pccom/lighting/+/+/result", "topic read pccom/v1/+/+/+/ack",
        WEB_ALERT_RULE,
        "topic read alerts/v1/+/+/+", "topic read status/v1/+/+/+",
    ]
    for a in registry["assets"]:
        dtype = "light" if a["kind"] == "lighting" else "led_display"
        base = a["field_site"] + "/" + dtype + "/" + a["device_code"]
        legacy = "pccom/lighting/" + a["field_site"] + "/" + a["device_code"]
        north = "pccom/v1/" + a["tenant_code"] + "/" + a["cloud_site"] + "/" + a["gateway_code"]
        acl += [
            "topic write commands/v1/" + base + "/dim",
            "topic write " + legacy + "/command",
            "topic write " + north + "/command",
            "topic write " + north + "/cmd",
        ]
        if a["kind"] == "led":
            acl += [
                "topic write commands/v1/" + base + "/content",
                "topic write commands/v1/" + base + "/emergency",
            ]
    gateways = set()
    certificate_map = []
    for a in registry["assets"]:
        identity = "esp32-" + a["device_id"]
        certificate(directory, identity)
        certificate_map.append({"device_code": a["device_code"], "field_site": a["field_site"],
                                "identity": identity, "directory": "pki/" + identity})
        dtype = "light" if a["kind"] == "lighting" else "led_display"
        base = a["field_site"] + "/" + dtype + "/" + a["device_code"]
        legacy = "pccom/lighting/" + a["field_site"] + "/" + a["device_code"]
        acl += ["", "user " + identity, "topic write telemetry/v1/" + base,
                "topic write " + legacy + "/telemetry", "topic read " + legacy + "/command",
                "topic write " + legacy + "/result", "topic read commands/v1/" + base + "/dim",
                "topic write commands/v1/" + base + "/dim/result",
                # W6: firmware publishes retained LWT status and signed vehicle alerts.
                "topic write status/v1/" + base, "topic write alerts/v1/" + base]
        if a["kind"] == "led":
            acl += [
                "topic read commands/v1/" + base + "/content",
                "topic write commands/v1/" + base + "/content/result",
                "topic read commands/v1/" + base + "/emergency",
                "topic write commands/v1/" + base + "/emergency/result",
            ]
        gateways.add((a["tenant_code"], a["cloud_site"], a["gateway_code"]))
    for tenant, site, gateway in gateways:
        identity = "gateway-" + hashlib.sha256((tenant + "/" + site + "/" + gateway).encode()).hexdigest()[:24]
        certificate(directory, identity)
        certificate_map.append({"tenant_code": tenant, "cloud_site": site, "gateway_code": gateway,
                                "identity": identity, "directory": "pki/" + identity})
        north = "pccom/v1/" + tenant + "/" + site + "/" + gateway
        acl += ["", "user " + identity, "topic write " + north + "/telemetry", "topic write " + north + "/ack",
                "topic read " + north + "/command", "topic read " + north + "/cmd"]
    if demo:
        certificate(directory, "svc-test")
        acl += ["", "user svc-test", "topic readwrite telemetry/v1/W5_DEMO/#",
                "topic readwrite commands/v1/W5_DEMO/#", "topic read dlq/v1/telemetry"]
    (directory / "acl").write_text("\n".join(acl) + "\n")
    (directory / "certificates.json").write_text(json.dumps(certificate_map, indent=2))
    os.chmod(directory / "acl", 0o444)
    (directory / "compose.env").write_text(
        "STAGING_HOST=" + host + "\nSTAGING_DEMO=" + ("1" if demo else "0") + "\n")
    os.chmod(directory / "compose.env", 0o600)
    print("Generated runtime files in " + str(directory) + ". Keep .staging out of Git.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--upgrade-w6", action="store_true")
    group.add_argument("--upgrade-w7", action="store_true")
    group.add_argument("--registry", type=Path)
    group.add_argument("--demo", action="store_true")
    p.add_argument("--directory", type=Path, default=ROOT / ".staging")
    args = p.parse_args()
    if args.upgrade_w6:
        upgrade_w6(args.directory)
        raise SystemExit(0)
    if args.upgrade_w7:
        upgrade_w7(args.directory)
        raise SystemExit(0)
    if not args.host:
        p.error("--host is required for a new runtime")
    document = demo_registry() if args.demo else json.loads(args.registry.read_text())
    if not args.demo and any(a.get("is_demo", False) for a in document["assets"]):
        p.error("Use --demo for synthetic assets; production registry must contain real identities")
    generate(args.host, document, args.directory, args.demo)
