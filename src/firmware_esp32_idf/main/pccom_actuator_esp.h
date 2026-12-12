/* ESP-IDF glue for the DIM actuator: LEDC PWM + relay GPIO.
 *
 * The rest of the firmware only sees pccom_actuator_state_t (portable) through
 * pccom_actuator_get(); this file is the only place that touches driver/ledc.h
 * and driver/gpio.h. Telemetry reports the *commanded* state, never a measured
 * light level, so the cloud must not treat it as physical readback.
 */
#ifndef PCCOM_ACTUATOR_ESP_H
#define PCCOM_ACTUATOR_ESP_H

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"

#include "pccom_actuator.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Initialize LEDC + relay GPIO. Returns an error if either output is not
 * available; the caller logs it and keeps the rest of the firmware running. */
esp_err_t pccom_actuator_init(void);

/* Apply a commanded brightness (0..100). The relay turns on for any value > 0.
 * Returns ESP_ERR_INVALID_STATE when pccom_actuator_init() has not succeeded. */
esp_err_t pccom_actuator_set(uint8_t pct);

/* Copy the last commanded state. Thread-safe (short critical section). */
void pccom_actuator_get(pccom_actuator_state_t *out);

#ifdef __cplusplus
}
#endif

#endif /* PCCOM_ACTUATOR_ESP_H */
