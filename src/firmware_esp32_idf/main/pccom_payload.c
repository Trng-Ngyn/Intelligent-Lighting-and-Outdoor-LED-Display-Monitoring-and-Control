#include "pccom_payload.h"

#include <inttypes.h>
#include <stdio.h>
#include <string.h>

static const char *bool_text(bool value)
{
    return value ? "true" : "false";
}

static const char *event_message(const char *event_name)
{
    if (event_name != NULL && strcmp(event_name, "VEHICLE_ENTER") == 0) {
        return "Vehicle entered parking position";
    }
    if (event_name != NULL && strcmp(event_name, "VEHICLE_EXIT") == 0) {
        return "Vehicle exited parking position";
    }
    return "Vehicle presence changed";
}

int pccom_render_telemetry_json(
    const char *device_id, const char *correlation_id, uint32_t sequence,
    int64_t source_time, float power_w, float energy_wh, float voltage_v,
    float current_a, float power_factor, float temperature_c,
    float ambient_lux, const pccom_sensor_snapshot_t *sensors, char *out,
    size_t out_size)
{
    if (device_id == NULL || correlation_id == NULL || sensors == NULL ||
        out == NULL || out_size == 0) {
        return -1;
    }

    const char *quality =
        (sensors->lux_valid && sensors->bh1750_ok) ? "GOOD" : "DEGRADED";

    return snprintf(
        out, out_size,
        "{\"schema_version\":\"1.0.0\",\"message_id\":\"%s\","
        "\"asset_id\":\"%s\",\"sequence\":%" PRIu32 ","
        "\"source_time\":%" PRId64 ",\"metrics\":{"
        "\"power_w\":%.2f,\"energy_wh\":%.2f,\"voltage_v\":%.2f,"
        "\"current_a\":%.3f,\"power_factor\":%.2f,"
        "\"temperature_c\":%.2f,\"ambient_lux\":%.1f,"
        "\"dimming_pct\":{\"value\":%u,\"unit\":\"%%\","
        "\"quality\":\"estimated\",\"evidence\":\"commanded\"},"
        "\"is_on\":{\"value\":%s,\"unit\":\"1\","
        "\"quality\":\"estimated\",\"evidence\":\"commanded\"}},"
        "\"sensors\":{\"occupancy\":%s,\"positions_mask\":%u,"
        "\"position\":%u,\"lux\":%.1f,\"lux_valid\":%s,"
        "\"bh1750_ok\":%s},"
        "\"brightness_pct\":%u,\"relay_state\":%s,"
        "\"state_source\":\"commanded\",\"quality\":\"%s\"}",
        correlation_id, device_id, sequence, source_time, power_w, energy_wh,
        voltage_v, current_a, power_factor, temperature_c, ambient_lux,
        (unsigned int)(sensors->actuator_valid ? sensors->dimming_pct : 0),
        bool_text(sensors->actuator_valid && sensors->relay_on),
        bool_text(sensors->occupancy), (unsigned int)sensors->positions_mask,
        (unsigned int)sensors->position, sensors->lux,
        bool_text(sensors->lux_valid), bool_text(sensors->bh1750_ok),
        (unsigned int)(sensors->actuator_valid ? sensors->dimming_pct : 0),
        bool_text(sensors->actuator_valid && sensors->relay_on), quality);
}

int pccom_render_vehicle_alert_json(
    const char *device_id, const char *event_name, uint32_t event_seq,
    int64_t source_time, int64_t ts_ms,
    const pccom_sensor_snapshot_t *sensors, char *out, size_t out_size)
{
    if (device_id == NULL || event_name == NULL || sensors == NULL ||
        out == NULL || out_size == 0) {
        return -1;
    }

    return snprintf(
        out, out_size,
        "{\"schema_version\":\"1.0.0\",\"alert_code\":\"%s\","
        "\"severity\":\"INFO\",\"message\":\"%s\",\"device_id\":\"%s\","
        "\"ts_ms\":%" PRId64 ",\"source_time\":%" PRId64 ","
        "\"event_seq\":%" PRIu32 ",\"sensors\":{\"occupancy\":%s,"
        "\"positions_mask\":%u,\"position\":%u,\"lux\":%.1f,"
        "\"lux_valid\":%s,\"bh1750_ok\":%s}}",
        event_name, event_message(event_name), device_id, ts_ms, source_time,
        event_seq, bool_text(sensors->occupancy),
        (unsigned int)sensors->positions_mask, (unsigned int)sensors->position,
        sensors->lux, bool_text(sensors->lux_valid),
        bool_text(sensors->bh1750_ok));
}
