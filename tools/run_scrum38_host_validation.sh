#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"

printf '\n[1/3] Scrum 38 integration scenarios\n'
python -m unittest tests.test_scrum38_integration -v

printf '\n[2/3] Existing lighting/output/safety regression tests\n'
python -m unittest tests.test_scrum28_output tests.test_lighting_control tests.test_safety_supervisor -v

printf '\n[3/3] C++ host tests\n'
bash tools/test_scrum28_cpp.sh

printf '\nSCRUM38_HOST_VALIDATION: PASS\n'
printf 'Scope: software/host simulation only; no physical hardware was measured.\n'
