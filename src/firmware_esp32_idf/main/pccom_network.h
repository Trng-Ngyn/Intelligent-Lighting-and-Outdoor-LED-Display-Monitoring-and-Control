#ifndef PCCOM_NETWORK_H
#define PCCOM_NETWORK_H

#include <stdbool.h>

#include "pccom_config.h"

/* Network Manager task: WiFi + SNTP + mTLS MQTT 5, giữ LWT và là nơi duy nhất
 * gọi esp_mqtt_client_publish(). W6 mở đường lệnh DIM: handler chỉ xếp result
 * vào publish_queue, Network Manager vẫn là nơi publish duy nhất. */
void pccom_network_task(void *arg);

/* Queue one already-signed message for the Network Manager to publish. Used by
 * the telemetry/alert path and by the DIM command result path. Thread-safe. */
bool pccom_network_enqueue(const pccom_publish_item_t *item);

#endif /* PCCOM_NETWORK_H */
