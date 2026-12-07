#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

if [[ $# -gt 1 || (${1:-} != "" && ${1:-} != "--quick") ]]; then
  echo "Usage: bash tools/staging/demo-w6.sh [--quick]" >&2
  exit 2
fi
docker version >/dev/null
docker compose version

export STAGING_DIR=./.staging-w6-demo
export STAGING_DEMO=1
export STAGING_API_IMAGE=pccom-w6-demo-api:local
export STAGING_AI_IMAGE=pccom-w6-demo-ai:local
export STAGING_MQTT_IMAGE=pccom-w6-demo-mqtt:local
export STAGING_WEB_IMAGE=pccom-w6-demo-web:local

compose=(docker compose -p pccom-w6-demo -f docker-compose.staging.yml -f docker-compose.w6-demo.yml)
"${compose[@]}" config --quiet
if [[ ! -e "$STAGING_DIR" ]]; then
  "${compose[@]}" build api
  docker run --rm --user "$(id -u):$(id -g)" \
    --mount "type=bind,source=$PWD,target=/workspace" "$STAGING_API_IMAGE" \
    python tools/staging/bootstrap.py --host localhost --demo --directory /workspace/.staging-w6-demo
fi

grep -qx 'STAGING_DEMO=1' "$STAGING_DIR/compose.env"
mkdir -p reports/w6-demo
"${compose[@]}" up -d --build --wait --wait-timeout 300 web ingestion ai-telemetry-adapter
# Each demo run starts its own observation window for the historical replay and F04.
"${compose[@]}" restart ai-telemetry-adapter
"${compose[@]}" --profile test run --rm -T verify-w6 python tools/staging/verify_w6.py "$@" \
  | tee reports/w6-demo/alert-smoke.txt

printf '\nWeb demo http://127.0.0.1:18080/alarms\n'
printf 'User staging-operator. Demo password file %s/secrets/operator_password\n' "$STAGING_DIR"
printf 'Demo evidence reports/w6-demo/alert-smoke.txt\n'

"${compose[@]}" --profile test run --rm -T --user "$(id -u):$(id -g)" \
  --volume "$PWD/reports/w6-demo:/run/w6-reports" verify-w6 \
  python /verify/evaluate_api.py --csv /verify/at06_demo.csv --taxonomy at06-v1 \
  --dataset-kind demo --environment docker-demo --batch-size 50 --warmup-batches 0 \
  --reuse-connection --health-url http://ai-inference:8000/health \
  --url http://ai-inference:8000/api/v1/ai/predict-anomaly \
  --out-dir /run/w6-reports --check-targets
