/* Sensor driver for W6: BH1750 over I2C + Hall A3144/reed switches on GPIO.
 *
 * The blocking I2C read and the GPIO ISR live here. Pure rules (lux conversion,
 * debounce, occupancy edges) are in pccom_sensor_logic.c so they can be tested
 * on the host without a board.
 */
#ifndef PCCOM_SENSORS_H
#define PCCOM_SENSORS_H

#include "esp_err.h"
#include "pccom_config.h"
#include "pccom_sensor_logic.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    pccom_debounce_t debounce[PCCOM_VEHICLE_MAX_POSITIONS];
    pccom_occupancy_t occupancy;
    bool lux_valid;
    float lux;
    bool bh1750_ok;
    uint32_t last_bh1750_retry_ms;
    uint32_t last_event_ms;
    uint32_t enter_count;
    uint32_t exit_count;
} pccom_sensor_state_t;

/* Initialize I2C/GPIO and register the ISR queue. Individual sensor failures
 * are logged but do not stop the firmware from publishing telemetry; the
 * corresponding field is reported as invalid instead. */
esp_err_t pccom_sensors_init(QueueHandle_t gpio_queue);

/* Snapshot the current GPIO levels into the debounce state. Call after
 * pccom_sensors_init() and before the ingestion loop starts. */
void pccom_sensors_state_init(pccom_sensor_state_t *state);

/* Read BH1750 if due. On failure the last valid lux is preserved and
 * state->lux_valid becomes false; it never overwrites it with a fake zero. */
void pccom_sensors_read_lux(pccom_sensor_state_t *state, uint32_t now_ms);

/* Poll the debounce state at a fixed cadence. Drains queued GPIO edges and
 * samples the current pin levels so a single edge still promotes after the
 * debounce window (an ISR edge alone never produces a second event). Returns
 * true and fills *event for VEHICLE_ENTER/VEHICLE_EXIT. Call in a loop so two
 * transitions in the same poll window are not lost. */
bool pccom_sensors_poll_gpio(pccom_sensor_state_t *state, uint32_t now_ms,
                             pccom_vehicle_event_t *event);

/* Backwards-compatible alias for pccom_sensors_poll_gpio(). */
bool pccom_sensors_drain_gpio(pccom_sensor_state_t *state, uint32_t now_ms,
                              pccom_vehicle_event_t *event);

const char *pccom_vehicle_event_name(pccom_vehicle_event_t event);

/* 1-based position of the lowest active bit, or 0 when no position is active. */
uint8_t pccom_sensors_first_active_position(const pccom_sensor_state_t *state);

#ifdef __cplusplus
}
#endif

#endif /* PCCOM_SENSORS_H */
