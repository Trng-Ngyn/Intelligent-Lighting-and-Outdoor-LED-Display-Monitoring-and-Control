/* Portable actuator state for the DIM path.
 *
 * The ESP32 output (LEDC PWM + relay GPIO) lives in pccom_actuator_esp.c. This
 * file only tracks the last *commanded* state so it can be rendered into
 * telemetry on the host and on the device with the same code. It is explicitly
 * not a measurement of the physical light output.
 */
#ifndef PCCOM_ACTUATOR_H
#define PCCOM_ACTUATOR_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    bool valid;         /* false until the hardware driver initialized */
    uint8_t dimming_pct; /* last commanded brightness, 0..100 */
    bool relay_on;       /* True whenever dimming_pct > 0 */
} pccom_actuator_state_t;

void pccom_actuator_state_init(pccom_actuator_state_t *state);

/* Apply a commanded brightness. Clamps to 0..100 and derives relay_on. */
void pccom_actuator_state_apply(pccom_actuator_state_t *state, uint8_t pct);

#ifdef __cplusplus
}
#endif

#endif /* PCCOM_ACTUATOR_H */
