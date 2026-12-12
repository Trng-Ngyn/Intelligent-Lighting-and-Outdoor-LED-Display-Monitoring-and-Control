/* Host harness for pccom_payload.c.
 *
 * Prints one rendered JSON message to stdout so the Python test can parse it
 * and verify the MQTT 5 signature with hmac/hashlib. Kept in tests/ because it
 * is not part of the firmware image.
 */
#include <stdio.h>
#include <string.h>

#include "pccom_payload.h"

#define CID "11111111-1111-4111-8111-111111111111"
#define TS_MS 1794660440618LL
#define SOURCE_TIME 1794660440LL
#define OUT_SIZE 1024

static int print_telemetry(bool degraded)
{
    pccom_sensor_snapshot_t sensors = {
        .occupancy = !degraded,
        .positions_mask = (uint8_t)(degraded ? 0 : 1),
        .position = (uint8_t)(degraded ? 0 : 1),
        .lux = degraded ? 98.7f : 123.4f,
        .lux_valid = !degraded,
        .bh1750_ok = !degraded,
        /* Commanded actuator state, never a measured light level. */
        .actuator_valid = true,
        .dimming_pct = (uint8_t)(degraded ? 0 : 65),
        .relay_on = !degraded,
    };
    char out[OUT_SIZE];
    const int written = pccom_render_telemetry_json(
        "LGT_NODE_001", CID, 7, SOURCE_TIME, 48.1f, 125.47f, 220.1f, 0.218f,
        0.95f, 47.0f, sensors.lux, &sensors, out, sizeof(out));
    if (written < 0 || (size_t)written >= sizeof(out)) {
        return 1;
    }
    fputs(out, stdout);
    return 0;
}

static int print_alert(const char *event_name, unsigned int event_seq,
                       bool occupancy, unsigned int mask, unsigned int position)
{
    pccom_sensor_snapshot_t sensors = {
        .occupancy = occupancy,
        .positions_mask = (uint8_t)mask,
        .position = (uint8_t)position,
        .lux = 88.8f,
        .lux_valid = true,
        .bh1750_ok = true,
        .actuator_valid = true,
        .dimming_pct = (uint8_t)(occupancy ? 65 : 0),
        .relay_on = occupancy,
    };
    char out[OUT_SIZE];
    const int written = pccom_render_vehicle_alert_json(
        "LGT_NODE_001", event_name, event_seq, SOURCE_TIME, TS_MS, &sensors,
        out, sizeof(out));
    if (written < 0 || (size_t)written >= sizeof(out)) {
        return 1;
    }
    fputs(out, stdout);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "telemetry-good") == 0) {
        return print_telemetry(false);
    }
    if (strcmp(argv[1], "telemetry-degraded") == 0) {
        return print_telemetry(true);
    }
    if (strcmp(argv[1], "alert-enter") == 0) {
        return print_alert("VEHICLE_ENTER", 3, true, 2, 2);
    }
    if (strcmp(argv[1], "alert-exit") == 0) {
        return print_alert("VEHICLE_EXIT", 4, false, 0, 0);
    }
    if (strcmp(argv[1], "too-small") == 0) {
        pccom_sensor_snapshot_t sensors = {
            .occupancy = false,
            .positions_mask = 0,
            .position = 0,
            .lux = 0.0f,
            .lux_valid = false,
            .bh1750_ok = false,
            .actuator_valid = false,
            .dimming_pct = 0,
            .relay_on = false,
        };
        char small[16];
        const int written = pccom_render_telemetry_json(
            "LGT_NODE_001", CID, 7, SOURCE_TIME, 48.1f, 125.47f, 220.1f,
            0.218f, 0.95f, 47.0f, 0.0f, &sensors, small, sizeof(small));
        return (written < 0 || (size_t)written >= sizeof(small)) ? 0 : 1;
    }
    return 2;
}
