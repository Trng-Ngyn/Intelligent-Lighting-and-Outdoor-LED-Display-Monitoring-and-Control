#!/bin/sh
# Optional Linux cron entry. Run as the approved operator, outside the release tree.
set -eu
umask 077
: "${W8_START:?Set approved UTC T0}"
: "${W8_RELEASE:?Set the approved candidate ID}"
: "${W8_APPROVAL:?Set the decision reference}"
: "${W8_OUT:?Set an absolute private directory}"
case "$W8_OUT" in
    /*) ;;
    *) echo "W8_OUT must be absolute" >&2; exit 2 ;;
esac
here=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
mkdir -p "$W8_OUT"
set -- --psql
if [ -n "${W8_CONTAINER:-}" ]; then
    set -- --container "$W8_CONTAINER"
elif [ "${W8_PSQL:-0}" != 1 ]; then
    echo "Set W8_CONTAINER, or W8_PSQL=1 for an explicitly configured psql client" >&2
    exit 2
fi
exec flock -n "$W8_OUT/.w8.lock" python3 "$here/observe.py" observe "$@" \
    --database "${W8_DATABASE:-pccom_staging}" --user "${W8_USER:-postgres}" \
    --start "$W8_START" --release "$W8_RELEASE" --approval "$W8_APPROVAL" \
    --out "$W8_OUT/observation"
