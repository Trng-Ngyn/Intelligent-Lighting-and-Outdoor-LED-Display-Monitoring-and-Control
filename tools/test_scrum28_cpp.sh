#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${TMPDIR:-/tmp}/scrum28_output_test"
SAFETY_OUT="${TMPDIR:-/tmp}/scrum28_safety_test"
COMMON=( -std=c++11 -Wall -Wextra -Werror
  -I"$ROOT/tests/cpp/host_stubs"
  -I"$ROOT/src/firmware_esp32/include" )
g++ "${COMMON[@]}" \
  "$ROOT/tests/cpp/test_scrum28_output.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/output/arc_power_mapper.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/output/pwm_010v_mapper.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/output/lighting_output.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/output/pwm_fade_controller.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/output/dali_bus_adapter.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/output/dali_output_adapter.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/output/esp32_pwm_010v_output.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/dali_controller.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/ntc_thermistor.cpp" \
  -o "$OUT"
"$OUT"

g++ "${COMMON[@]}" \
  "$ROOT/tests/cpp/test_safety_supervisor.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/safety_supervisor.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/fault_manager.cpp" \
  -o "$SAFETY_OUT"
"$SAFETY_OUT"

for source in \
  "$ROOT/src/firmware_esp32/src/lighting_control/thermal_engine.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/offline_fallback_manager.cpp" \
  "$ROOT/src/firmware_esp32/src/lighting_control/fade_controller.cpp"; do
  object="${TMPDIR:-/tmp}/$(basename "$source").o"
  g++ "${COMMON[@]}" -c "$source" -o "$object"
done

echo "SCRUM28_CPP_HOST_AND_SAFETY_TESTS: PASS"
