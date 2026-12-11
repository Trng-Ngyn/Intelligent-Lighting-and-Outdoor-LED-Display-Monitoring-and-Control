#!/usr/bin/env bash
set -o pipefail

PROJECT="${STAGING_PROJECT:-pccom-staging}"
EXPECTED="${STAGING_EXPECTED_CONTAINERS:-15}"
ROOT="${STAGING_ROOT:-/opt/pccom}"

STATUS=FAIL
TOTAL=unknown
UNHEALTHY=unknown
HTTPS=unavailable

if TOTAL=$(docker ps -q \
     --filter "label=com.docker.compose.project=$PROJECT" \
     | wc -l) &&
   UNHEALTHY=$(docker ps -q \
     --filter "label=com.docker.compose.project=$PROJECT" \
     --filter health=unhealthy | wc -l) &&
   HTTPS=$(curl -fsS --max-time 10 \
     --cacert "$ROOT/.staging/ca/ca.crt" \
     https://localhost/health 2>/dev/null) &&
   [ "$TOTAL" -eq "$EXPECTED" ] &&
   [ "$UNHEALTHY" -eq 0 ] &&
   [ "$HTTPS" = "ok" ]; then
  STATUS=PASS
fi

printf '%s | Containers=%s/%s | Unhealthy=%s | HTTPS=%s | %s\n' \
  "$(date -Is)" "$TOTAL" "$EXPECTED" \
  "$UNHEALTHY" "$HTTPS" "$STATUS"

[ "$STATUS" = "PASS" ]
