#include "pccom_reserved.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "esp_log.h"

#include "pccom_actuator_esp.h"
#include "pccom_network.h"
#include "pccom_security.h"

static const char *TAG = "pccom-reserved";

/* Rejects QoS 1 redelivery of the same command_id before touching the output. */
static pccom_command_replay_t s_replay;

static bool starts_with(const char *text, const char *prefix)
{
    return text != NULL && strncmp(text, prefix, strlen(prefix)) == 0;
}

bool pccom_is_reserved_namespace(const char *topic)
{
    return starts_with(topic, "commands/v1/") || starts_with(topic, "pccom/v1/");
}

void pccom_reserved_topics(const pccom_config_t *cfg, char *dim_topic,
                           size_t dim_size, char *result_topic, size_t result_size)
{
    if (cfg == NULL) {
        return;
    }
    if (dim_topic != NULL && dim_size > 0) {
        snprintf(dim_topic, dim_size, "commands/v1/%s/%s/%s/dim",
                 cfg->site_id, cfg->device_type, cfg->device_id);
    }
    if (result_topic != NULL && result_size > 0) {
        snprintf(result_topic, result_size, "commands/v1/%s/%s/%s/dim/result",
                 cfg->site_id, cfg->device_type, cfg->device_id);
    }
}

bool pccom_reserved_is_dim_topic(const pccom_config_t *cfg, const char *topic)
{
    char expected[PCCOM_TOPIC_MAX];
    if (cfg == NULL || topic == NULL) {
        return false;
    }
    pccom_reserved_topics(cfg, expected, sizeof(expected), NULL, 0);
    return strcmp(topic, expected) == 0;
}

static int64_t last_commanded_value(void)
{
    pccom_actuator_state_t state;
    pccom_actuator_get(&state);
    return state.valid ? (int64_t)state.dimming_pct : 0;
}

static void publish_result(const pccom_config_t *cfg,
                           const uint8_t device_key[32],
                           const char *command_id, const char *status,
                           const char *reason, int observed_value,
                           const char *evidence_source)
{
    char result_topic[PCCOM_TOPIC_MAX];
    char ts_ms[21];
    char signature[65];
    pccom_publish_item_t item;

    if (command_id == NULL || command_id[0] == '\0') {
        return;
    }
    if (!pccom_epoch_ms(ts_ms)) {
        ESP_LOGE(TAG, "không lấy được epoch ms cho command result");
        return;
    }
    pccom_reserved_topics(cfg, NULL, 0, result_topic, sizeof(result_topic));

    char rendered[PCCOM_PAYLOAD_MAX];
    const int64_t device_time = strtoll(ts_ms, NULL, 10) / 1000;
    const int written = pccom_render_dim_result_json(
        command_id, cfg->device_id, device_time, status, reason, observed_value,
        evidence_source, rendered, sizeof(rendered));
    if (written < 0 || (size_t)written >= sizeof(rendered)) {
        ESP_LOGE(TAG, "command result vượt quá %d bytes", PCCOM_PAYLOAD_MAX - 1);
        return;
    }

    /* The protocol requires the result to reuse the command's correlation_id.
     * Cloud matches on command_id, so sign with command_id as the correlation
     * header instead of the inbound correlation_id. */
    if (pccom_sign_message(device_key, result_topic, command_id, ts_ms, rendered,
                           signature) != ESP_OK) {
        return;
    }

    memset(&item, 0, sizeof(item));
    strncpy(item.topic, result_topic, sizeof(item.topic) - 1);
    strncpy(item.payload, rendered, sizeof(item.payload) - 1);
    strncpy(item.correlation_id, command_id, sizeof(item.correlation_id) - 1);
    strncpy(item.ts_ms, ts_ms, sizeof(item.ts_ms) - 1);
    strncpy(item.signature, signature, sizeof(item.signature) - 1);
    item.qos = PCCOM_MQTT_QOS;
    item.retain = 0;

    if (pccom_network_enqueue(&item)) {
        ESP_LOGI(TAG, "đã xếp dim/result status=%s command_id=%s observed=%d",
                 status, command_id, observed_value);
    } else {
        ESP_LOGW(TAG, "dim/result bị drop do publish queue đầy command_id=%s",
                 command_id);
    }
}

esp_err_t pccom_handle_reserved_command(const pccom_config_t *cfg,
                                        const uint8_t device_key[32],
                                        const char *topic, const char *payload,
                                        size_t len,
                                        const pccom_command_headers_t *headers)
{
    if (cfg == NULL || device_key == NULL || topic == NULL || payload == NULL ||
        headers == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    if (!pccom_reserved_is_dim_topic(cfg, topic)) {
        ESP_LOGW(TAG, "bỏ lệnh trên topic không phải dim của thiết bị này");
        return ESP_ERR_NOT_SUPPORTED;
    }
    if (!headers->complete) {
        ESP_LOGW(TAG, "bỏ lệnh thiếu User Properties bắt buộc");
        return ESP_ERR_INVALID_ARG;
    }

    /* Authenticate before parsing so an unauthenticated payload never reaches
     * the JSON/actuator path and never produces a signed response. */
    if (!pccom_verify_message(device_key, topic, headers->correlation_id,
                              headers->ts_ms, payload, len,
                              headers->signature)) {
        ESP_LOGW(TAG, "bỏ lệnh có chữ ký không hợp lệ");
        return ESP_ERR_INVALID_CRC;
    }

    char now_ms_text[21];
    if (!pccom_epoch_ms(now_ms_text)) {
        return ESP_FAIL;
    }
    const int64_t now_ms = strtoll(now_ms_text, NULL, 10);
    const int64_t header_ts_ms = strtoll(headers->ts_ms, NULL, 10);

    pccom_dim_command_t cmd;
    if (!pccom_command_parse_dim(payload, len, &cmd)) {
        ESP_LOGW(TAG, "lệnh DIM không hợp lệ (action/giá trị/trường bắt buộc)");
        if (cmd.command_id[0] != '\0') {
            publish_result(cfg, device_key, cmd.command_id, "REJECTED",
                           "Malformed or unsupported DIM command",
                           (int)last_commanded_value(), "COMMANDED");
        }
        return ESP_ERR_INVALID_ARG;
    }

    const pccom_dim_outcome_t outcome =
        pccom_command_validate_dim(&cmd, now_ms, header_ts_ms);
    if (outcome == PCCOM_DIM_REJECTED) {
        ESP_LOGW(TAG, "bỏ lệnh DIM có ts_ms ngoài cửa sổ replay");
        publish_result(cfg, device_key, cmd.command_id, "REJECTED",
                       "ts_ms outside the 30 second replay window",
                       (int)last_commanded_value(), "COMMANDED");
        return ESP_ERR_INVALID_STATE;
    }
    if (outcome == PCCOM_DIM_EXPIRED) {
        ESP_LOGW(TAG, "lệnh DIM hết hạn trước khi thực thi");
        publish_result(cfg, device_key, cmd.command_id, "EXPIRED",
                       "Command expired before execution",
                       (int)last_commanded_value(), "COMMANDED");
        return ESP_ERR_TIMEOUT;
    }

    if (pccom_command_replay_check_and_add(&s_replay, cmd.command_id)) {
        ESP_LOGW(TAG, "bỏ lệnh DIM trùng command_id (QoS 1 redelivery)");
        return ESP_OK;
    }

    const esp_err_t err = pccom_actuator_set((uint8_t)cmd.requested_value);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "actuator không nhận lệnh: %s", esp_err_to_name(err));
        publish_result(cfg, device_key, cmd.command_id, "REJECTED",
                       "Actuator unavailable", (int)last_commanded_value(),
                       "COMMANDED");
        return err;
    }

    /* evidence_source is COMMANDED_PWM: this is the value the firmware drove,
     * not a measurement of the emitted light. Cloud must not mark the command
     * verified from this alone (RFP evidence layers). */
    publish_result(cfg, device_key, cmd.command_id, "EXECUTED",
                   "DIM applied (commanded state)", cmd.requested_value,
                   "COMMANDED_PWM");
    return ESP_OK;
}
