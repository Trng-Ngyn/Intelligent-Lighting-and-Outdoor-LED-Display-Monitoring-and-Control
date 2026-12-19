/* Portable JSON renderers for the ESP-IDF firmware.
 *
 * The firmware must not allocate heap while serializing a message. These
 * functions only use snprintf into the caller's fixed buffer. They have no
 * ESP-IDF dependency so the host tests compile and verify the same source.
 */
#ifndef PCCOM_PAYLOAD_H
#define PCCOM_PAYLOAD_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Sensor fields embedded in telemetry and vehicle alerts. Values come from
 * pccom_sensor_state_t, but this struct keeps the renderer testable on host. */
typedef struct {
    bool occupancy;
    uint8_t positions_mask;
    uint8_t position; /* 1-based active position, 0 when none */
    float lux;        /* last valid lux; never replaced by a fake zero */
    bool lux_valid;
    bool bh1750_ok;

    /* Last commanded actuator state. Deliberately named "dimming" so cloud
     * consumers cannot confuse it with a measured light level. */
    bool actuator_valid;
    uint8_t dimming_pct;
    bool relay_on;
} pccom_sensor_snapshot_t;

/* Render Annex C telemetry plus a top-level "sensors" object.
 * Returns the snprintf length: negative on error, >= out_size when truncated.
 * Callers must reject a truncated result instead of signing it. */
int pccom_render_telemetry_json(
    const char *device_id, const char *correlation_id, uint32_t sequence,
    int64_t source_time, float power_w, float energy_wh, float voltage_v,
    float current_a, float power_factor, float temperature_c,
    float ambient_lux, const pccom_sensor_snapshot_t *sensors, char *out,
    size_t out_size);

/* Render an alerts/v1 vehicle presence event. event_name is the alert_code
 * (VEHICLE_ENTER / VEHICLE_EXIT). source_time is epoch seconds, ts_ms is epoch
 * milliseconds and must match the MQTT user property. */
int pccom_render_vehicle_alert_json(
    const char *device_id, const char *event_name, uint32_t event_seq,
    int64_t source_time, int64_t ts_ms,
    const pccom_sensor_snapshot_t *sensors, char *out, size_t out_size);

#ifdef __cplusplus
}
#endif

#endif /* PCCOM_PAYLOAD_H */
