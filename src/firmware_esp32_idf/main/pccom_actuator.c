#include "pccom_actuator.h"

#include <stddef.h>

void pccom_actuator_state_init(pccom_actuator_state_t *state)
{
    if (state == NULL) {
        return;
    }
    state->valid = false;
    state->dimming_pct = 0;
    state->relay_on = false;
}

void pccom_actuator_state_apply(pccom_actuator_state_t *state, uint8_t pct)
{
    if (state == NULL) {
        return;
    }
    if (pct > 100) {
        pct = 100;
    }
    state->dimming_pct = pct;
    state->relay_on = pct > 0;
}
