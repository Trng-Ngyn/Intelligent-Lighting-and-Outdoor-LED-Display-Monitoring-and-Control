#ifndef PCCOM_RESERVED_H
#define PCCOM_RESERVED_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "pccom_command.h"
#include "pccom_config.h"

#ifdef __cplusplus
extern "C" {
#endif

/* MQTT 5 user properties that authenticate a southbound command. */
typedef struct {
    char correlation_id[37];
    char ts_ms[21];
    char signature[65];
    bool complete; /* true only when all three were present and fit */
} pccom_command_headers_t;

bool pccom_is_reserved_namespace(const char *topic);

void pccom_reserved_topics(const pccom_config_t *cfg, char *dim_topic,
                           size_t dim_size, char *result_topic, size_t result_size);

/* True when topic is exactly this device's commands/v1/.../dim topic. */
bool pccom_reserved_is_dim_topic(const pccom_config_t *cfg, const char *topic);

/* Handle one inbound DIM command. Verifies the HMAC before parsing, enforces
 * the replay window/expiry, actuates PWM/relay, and queues a signed result.
 * Bad signature or replay is dropped silently (no result). */
esp_err_t pccom_handle_reserved_command(const pccom_config_t *cfg,
                                        const uint8_t device_key[32],
                                        const char *topic, const char *payload,
                                        size_t len,
                                        const pccom_command_headers_t *headers);

#ifdef __cplusplus
}
#endif

#endif /* PCCOM_RESERVED_H */
