#ifndef PCCOM_SECURITY_H
#define PCCOM_SECURITY_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "pccom_config.h"

/* Firmware không dẫn xuất từ master secret: device key 32 byte đã được host
 * tính bằng HMAC-SHA256(master, "{site}/{device_type}/{device_id}") và nạp
 * qua provisioning. Hàm này chỉ copy key đã lưu trong NVS. */
esp_err_t pccom_copy_device_key(const pccom_config_t *cfg, uint8_t key[32]);

/* canonical = "v1\n{topic}\n{correlation_id}\n{ts_ms}\n{payload}" */
esp_err_t pccom_sign_message(const uint8_t key[32], const char *topic,
                             const char *correlation_id, const char *ts_ms,
                             const char *payload, char signature_hex[65]);

/* Length-aware variant for inbound MQTT payloads, which are not NUL
 * terminated. payload_len is the exact byte count covered by the signature. */
esp_err_t pccom_sign_message_n(const uint8_t key[32], const char *topic,
                               const char *correlation_id, const char *ts_ms,
                               const char *payload, size_t payload_len,
                               char signature_hex[65]);

/* Verify an inbound signature. The comparison runs over the full digest and
 * does not early-exit on the first differing byte. */
bool pccom_verify_message(const uint8_t key[32], const char *topic,
                          const char *correlation_id, const char *ts_ms,
                          const char *payload, size_t payload_len,
                          const char *signature_hex);

void pccom_new_uuid4(char out[37]);
bool pccom_epoch_ms(char out[21]);

/* Vector công khai do src/iot_protocol/signing.py sinh ra; dùng để đối chiếu
 * HMAC C với Python ngay khi boot. Không phải secret field. */
bool pccom_security_selftest(void);

#endif /* PCCOM_SECURITY_H */
