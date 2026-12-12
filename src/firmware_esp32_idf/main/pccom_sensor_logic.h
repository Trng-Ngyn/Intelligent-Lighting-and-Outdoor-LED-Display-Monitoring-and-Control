/* Portable sensor logic for the ESP32 firmware.
 *
 * This module intentionally has no ESP-IDF dependency: the same code is
 * compiled into the firmware and into the host test harness
 * (tests/cpp/test_sensor_logic.cpp). Keep blocking I/O, FreeRTOS and logging
 * out of this file so the behaviour can be verified without a board.
 */
#ifndef PCCOM_SENSOR_LOGIC_H
#define PCCOM_SENSOR_LOGIC_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define PCCOM_VEHICLE_MAX_POSITIONS 4

/* BH1750 native counts -> lux. Returns false for the 0xFFFF overflow/error
 * marker so callers can mark the sample invalid instead of publishing a fake
 * 0 lux value. */
bool pccom_bh1750_raw_to_lux(uint16_t raw, float *lux_out);

typedef struct {
    bool initialized;
    bool raw_active;
    bool stable_active;
    uint32_t candidate_since_ms;
} pccom_debounce_t;

void pccom_debounce_init(pccom_debounce_t *state, bool initial_level);

/* Feed one raw (logical) level. Returns the stable level and sets *changed
 * when the debounced level changed during this call. A level must remain
 * unchanged for debounce_ms before it becomes stable. */
bool pccom_debounce_update(pccom_debounce_t *state, bool raw_active,
                           uint32_t now_ms, uint32_t debounce_ms,
                           bool *changed);

/* Promote the current raw level after the stable window has elapsed without
 * another raw sample. This is required in the firmware because an ISR only
 * delivers an edge: if the sensor changes once and stays there, no second
 * edge arrives to trigger promotion. Returns the stable level. */
bool pccom_debounce_tick(pccom_debounce_t *state, uint32_t now_ms,
                         uint32_t debounce_ms);

typedef enum {
    PCCOM_VEHICLE_EVENT_NONE = 0,
    PCCOM_VEHICLE_EVENT_ENTER,
    PCCOM_VEHICLE_EVENT_EXIT,
} pccom_vehicle_event_t;

typedef struct {
    bool present;
    uint8_t positions_mask;
    uint32_t enter_count;
    uint32_t exit_count;
} pccom_occupancy_t;

void pccom_occupancy_init(pccom_occupancy_t *occupancy);

/* Update from the bitmask of active positions (bit 0 = position 1). Returns an
 * edge event only when overall presence changes, not when one position moves
 * to another while a vehicle is still present. */
pccom_vehicle_event_t pccom_occupancy_update(pccom_occupancy_t *occupancy,
                                             uint8_t positions_mask);

#ifdef __cplusplus
}
#endif

#endif /* PCCOM_SENSOR_LOGIC_H */
