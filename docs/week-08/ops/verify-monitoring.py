import json
import subprocess
import urllib.request
import urllib.parse
from datetime import datetime, timezone

PROJECT = "pccom-staging"

def docker(*args):
    return subprocess.check_output(
        ["sudo", "docker", *args], text=True
    ).strip()

def request(url, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)

    with urllib.request.urlopen(url, timeout=15) as r:
        assert r.status == 200
        return r.read().decode()

def get_json(url, params=None):
    return json.loads(request(url, params))

print("===== MONITORING VERIFICATION =====")
print(datetime.now(timezone.utc).isoformat())

print("\n===== GRAFANA HEALTH =====")

grafana = get_json(
    "http://127.0.0.1:3000/api/health"
)

assert grafana["database"] == "ok"

print(grafana)
print("GRAFANA HEALTH: PASS")

print("\n===== PROMETHEUS READINESS =====")

prom = "http://127.0.0.1:9090"

print(request(prom + "/-/ready"))
print("PROMETHEUS READINESS: PASS")

print("\n===== PROMETHEUS SCRAPE TARGETS =====")

targets = get_json(prom + "/api/v1/targets")
assert targets["status"] == "success"

jobs = set()

for target in targets["data"]["activeTargets"]:
    job = target["labels"]["job"]
    health = target["health"]

    print(job, target["scrapeUrl"], health)

    assert health == "up", job
    jobs.add(job)

assert {"prometheus", "pccom-api", "containers"} <= jobs

print("PROMETHEUS TARGETS: PASS")

print("\n===== CADVISOR METRICS =====")

metrics = get_json(
    prom + "/api/v1/query",
    {"query": "count(container_last_seen)"}
)

assert metrics["status"] == "success"

result = metrics["data"]["result"]
assert result

count = float(result[0]["value"][1])
assert count > 0

print("Container metric series:", count)
print("CADVISOR METRICS: PASS")

print("\n===== LOKI READINESS =====")

container = json.loads(
    docker("inspect", PROJECT + "-loki-1")
)[0]

ip = container["NetworkSettings"]["Networks"][
    PROJECT + "_monitor"
]["IPAddress"]

loki = f"http://{ip}:3100"

print(request(loki + "/ready"))
print("LOKI READINESS: PASS")

print("\n===== ALLOY TO LOKI LOG PIPELINE =====")

logs = get_json(
    loki + "/loki/api/v1/query",
    {
        "query":
        'sum(count_over_time({container="pccom-staging-mosquitto-1"}[10m]))'
    }
)

assert logs["status"] == "success"

result = logs["data"]["result"]
assert result, "No recent Mosquitto logs found"

count = float(result[0]["value"][1])
assert count > 0

print("Mosquitto log entries in last 10 minutes:", count)
print("ALLOY TO LOKI PIPELINE: PASS")

print("\n===== MONITORING CONTAINERS =====")

for service in [
    "grafana", "prometheus", "cadvisor",
    "loki", "alloy", "socket-proxy", "portainer"
]:
    name = f"{PROJECT}-{service}-1"

    state = docker(
        "inspect", name,
        "--format", "{{.State.Status}}"
    )

    assert state == "running", service
    print(service, state)

print("MONITORING CONTAINER STATUS: PASS")

print("\nMONITORING VERIFICATION: PASS")
