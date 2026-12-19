#include "pccom_sensor_logic.h"

#include <stddef.h>

#define PCCOM_BH1750_COUNTS_PER_LUX 1.2f
#define PCCOM_POSITION_MASK ((1u << PCCOM_VEHICLE_MAX_POSITIONS) - 1u)

bool pccom_bh1750_raw_to_lux(uint16_t raw, float *lux_out)
{
    if (lux_out == NULL || raw == 0xFFFFu) {
        return false;
    }
    /* Default MTreg (69): lux = counts / 1.2. Keep the raw value visible to
     * callers so a future MTreg change can adjust the divisor in one place. */
    *lux_out = (float)raw / PCCOM_BH1750_COUNTS_PER_LUX;
    return true;
}

void pccom_debounce_init(pccom_debounce_t *state, bool initial_level)
{
    if (state == NULL) {
        return;
    }
    state->initialized = true;
    state->raw_active = initial_level;
    state->stable_active = initial_level;
    state->candidate_since_ms = 0;
}

bool pccom_debounce_update(pccom_debounce_t *state, bool raw_active,
                           uint32_t now_ms, uint32_t debounce_ms,
                           bool *changed)
{
    if (changed != NULL) {
        *changed = false;
    }
    if (state == NULL) {
        return false;
    }
    if (!state->initialized) {
        pccom_debounce_init(state, raw_active);
        return state->stable_active;
    }

    if (raw_active != state->raw_active) {
        state->raw_active = raw_active;
        state->candidate_since_ms = now_ms;
    }

    if (state->stable_active != state->raw_active &&
        (uint32_t)(now_ms - state->candidate_since_ms) >= debounce_ms) {
        state->stable_active = state->raw_active;
        if (changed != NULL) {
            *changed = true;
        }
    }
    return state->stable_active;
}

bool pccom_debounce_tick(pccom_debounce_t *state, uint32_t now_ms,
                         uint32_t debounce_ms)
{
    if (state == NULL || !state->initialized) {
        return false;
    }
    if (state->stable_active != state->raw_active &&
        (uint32_t)(now_ms - state->candidate_since_ms) >= debounce_ms) {
        state->stable_active = state->raw_active;
    }
    return state->stable_active;
}

void pccom_occupancy_init(pccom_occupancy_t *occupancy)
{
    if (occupancy == NULL) {
        return;
    }
    occupancy->present = false;
    occupancy->positions_mask = 0;
    occupancy->enter_count = 0;
    occupancy->exit_count = 0;
}

pccom_vehicle_event_t pccom_occupancy_update(pccom_occupancy_t *occupancy,
                                             uint8_t positions_mask)
{
    if (occupancy == NULL) {
        return PCCOM_VEHICLE_EVENT_NONE;
    }

    const uint8_t mask = (uint8_t)(positions_mask & PCCOM_POSITION_MASK);
    occupancy->positions_mask = mask;
    const bool present = mask != 0;

    if (present && !occupancy->present) {
        occupancy->present = true;
        occupancy->enter_count++;
        return PCCOM_VEHICLE_EVENT_ENTER;
    }
    if (!present && occupancy->present) {
        occupancy->present = false;
        occupancy->exit_count++;
        return PCCOM_VEHICLE_EVENT_EXIT;
    }
    return PCCOM_VEHICLE_EVENT_NONE;
}
