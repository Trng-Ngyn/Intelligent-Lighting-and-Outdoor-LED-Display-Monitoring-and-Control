import json
import hashlib
import subprocess
from pathlib import Path
from datetime import datetime, timezone

W8 = Path.home() / "W8-TL"

release = W8 / "release/20261216-r1"

manifest = json.loads(
    (release / "Release-Freeze-Manifest.json").read_text()
)

def docker(*args):
    return subprocess.check_output(
        ["sudo", "docker", *args],
        text=True
    ).strip()

print("===== RELEASE BASELINE VERIFICATION =====")
print(datetime.now(timezone.utc).isoformat())

assert manifest["release"] == "20261216-r1"
assert manifest["project"] == "pccom-staging"
assert len(manifest["services"]) == 16

print("Release:", manifest["release"])

print("\n===== COMPOSE INTEGRITY =====")

compose = Path.home() / "W7-TL/source/docker-compose.staging.yml"

actual_hash = hashlib.sha256(
    compose.read_bytes()
).hexdigest()

print("Expected:", manifest["compose_sha256"])
print("Actual:  ", actual_hash)

assert actual_hash == manifest["compose_sha256"]

print("COMPOSE INTEGRITY: PASS")

print("\n===== IMAGE AND CONTAINER VERIFICATION =====")

running = 0
completed = 0
unique_images = set()

for service, record in sorted(manifest["services"].items()):

    name = f"pccom-staging-{service}-1"

    info = json.loads(docker("inspect", name))[0]

    assert info["Config"]["Labels"][
        "com.docker.compose.project"
    ] == "pccom-staging"

    expected = record["image_id"]
    actual = info["Image"]

    frozen = docker(
        "image", "inspect",
        record["frozen_tag"],
        "--format", "{{.Id}}"
    )

    assert actual == expected, f"{service}: image drift"
    assert frozen == expected, f"{service}: frozen tag drift"

    state = info["State"]

    if service == "migrate":
        assert state["Status"] == "exited"
        assert state["ExitCode"] == 0
        completed += 1
    else:
        assert state["Status"] == "running"
        assert state.get("Health", {}).get(
            "Status", "none"
        ) not in ("unhealthy", "starting")
        running += 1

    unique_images.add(actual)

    print(
        f"PASS | {service} | "
        f"{state['Status']} | {actual[:24]}"
    )

assert running == 15
assert completed == 1
assert len(unique_images) == 12

print("\n===== SUMMARY =====")

print("Service count:", len(manifest["services"]))
print("Running services:", running)
print("Completed migration:", completed)
print("Unique images:", len(unique_images))

print("IMAGE DRIFT: NONE")
print("FROZEN TAG DRIFT: NONE")
print("RELEASE BASELINE VERIFICATION: PASS")
