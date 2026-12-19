#include "pccom_telemetry.h"

#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "esp_log.h"
#include "esp_random.h"
#include "esp_task_wdt.h"
#include "freertos/task.h"

#include "pccom_nvs.h"
#include "pccom_actuator_esp.h"
#include "pccom_network.h"
#include "pccom_payload.h"
#include "pccom_security.h"
#include "pccom_sensors.h"

static const char *TAG = "pccom-telemetry";

/* W6 telemetry source:
 * - ambient_lux and the top-level "sensors" object come from BH1750 + Hall /
 *   reed switches through pccom_sensors.
 * - power/energy/voltage/current/power_factor/temperature are still simulated
 *   with jitter.
 * - dimming_pct / relay_state are the last *commanded* actuator state, not a
 *   measured light level. They are tagged quality=estimated/evidence=commanded
 *   so the cloud does not mark a DIM command verified from them.
 * All serialization happens in pccom_payload.c with snprintf into static
 * buffers: no heap allocation while building or signing a message. */

static void build_topic(const pccom_config_t *cfg, const char *category,
                        char out[PCCOM_TOPIC_MAX])
{
    snprintf(out, PCCOM_TOPIC_MAX, "%s/v1/%s/%s/%s",
             category, cfg->site_id, cfg->device_type, cfg->device_id);
}

static float jitter_tenths(uint32_t max_tenths)
{
    return (float)(esp_random() % max_tenths) / 10.0f;
}

static uint32_t monotonic_ms(void)
{
    return (uint32_t)(xTaskGetTickCount() * portTICK_PERIOD_MS);
}

static bool time_and_mqtt_ready(const pccom_context_t *ctx)
{
    const EventBits_t bits = xEventGroupGetBits(ctx->events);
    return (bits & (PCCOM_SNTP_SYNCED_BIT | PCCOM_MQTT_CONNECTED_BIT)) ==
           (PCCOM_SNTP_SYNCED_BIT | PCCOM_MQTT_CONNECTED_BIT);
}

static void snapshot_sensors(const pccom_sensor_state_t *state,
                             pccom_sensor_snapshot_t *out)
{
    out->occupancy = state->occupancy.present;
    out->positions_mask = state->occupancy.positions_mask;
    out->position = pccom_sensors_first_active_position(state);
    out->lux = state->lux;
    out->lux_valid = state->lux_valid;
    out->bh1750_ok = state->bh1750_ok;

    pccom_actuator_state_t actuator;
    pccom_actuator_get(&actuator);
    out->actuator_valid = actuator.valid;
    out->dimming_pct = actuator.dimming_pct;
    out->relay_on = actuator.relay_on;
}

/* q_publish policy (len 8): drop-oldest, newest message wins. The queue helper
 * lives in Network Manager because it is the only MQTT publisher. */
static bool enqueue_publish(pccom_context_t *ctx,
                            const pccom_publish_item_t *item)
{
    if (pccom_network_enqueue(item)) {
        return true;
    }
    ESP_LOGW(TAG, "q_publish đầy, drop-oldest topic=%s dropped=%lu",
             item->topic, (unsigned long)ctx->dropped_publishes);
    return false;
}

static void publish_vehicle_event(pccom_context_t *ctx,
                                  const pccom_config_t *cfg,
                                  const uint8_t device_key[32],
                                  const char *alert_topic,
                                  const pccom_sensor_state_t *sensors,
                                  pccom_vehicle_event_t event)
{
    /* No offline buffering: if time or MQTT is not ready, skip the event
     * without consuming event_seq. The next real edge will publish normally. */
    if (!time_and_mqtt_ready(ctx)) {
        ESP_LOGW(TAG, "bỏ %s: chưa sẵn sàng time/MQTT",
                 pccom_vehicle_event_name(event));
        return;
    }

    uint32_t event_seq = 0;
    if (pccom_nvs_next_event_sequence(&event_seq) != ESP_OK) {
        ESP_LOGE(TAG, "không tăng được event_seq");
        return;
    }

    char correlation_id[37];
    char ts_ms[21];
    char signature[65];
    pccom_new_uuid4(correlation_id);
    if (!pccom_epoch_ms(ts_ms)) {
        ESP_LOGE(TAG, "không lấy được epoch ms cho alert");
        return;
    }
    const int64_t ts_value = strtoll(ts_ms, NULL, 10);

    pccom_sensor_snapshot_t snapshot;
    snapshot_sensors(sensors, &snapshot);

    char rendered[PCCOM_PAYLOAD_MAX];
    const int written = pccom_render_vehicle_alert_json(
        cfg->device_id, pccom_vehicle_event_name(event), event_seq,
        (int64_t)time(NULL), ts_value, &snapshot, rendered, sizeof(rendered));
    if (written < 0 || (size_t)written >= sizeof(rendered)) {
        ESP_LOGE(TAG, "alert payload vượt quá %d bytes", PCCOM_PAYLOAD_MAX - 1);
        return;
    }

    if (pccom_sign_message(device_key, alert_topic, correlation_id, ts_ms,
                           rendered, signature) != ESP_OK) {
        return;
    }

    pccom_publish_item_t item;
    memset(&item, 0, sizeof(item));
    strncpy(item.topic, alert_topic, sizeof(item.topic) - 1);
    strncpy(item.payload, rendered, sizeof(item.payload) - 1);
    strncpy(item.correlation_id, correlation_id, sizeof(item.correlation_id) - 1);
    strncpy(item.ts_ms, ts_ms, sizeof(item.ts_ms) - 1);
    strncpy(item.signature, signature, sizeof(item.signature) - 1);
    item.qos = PCCOM_MQTT_QOS;
    item.retain = 0;

    if (enqueue_publish(ctx, &item)) {
        ESP_LOGI(TAG, "đã xếp %s event_seq=%" PRIu32 " occupancy=%d mask=0x%02x",
                 pccom_vehicle_event_name(event), event_seq,
                 (int)sensors->occupancy.present,
                 (unsigned int)sensors->occupancy.positions_mask);
    }
}

void pccom_telemetry_task(void *arg)
{
    pccom_context_t *ctx = (pccom_context_t *)arg;
    if (ctx == NULL) {
        (void)esp_task_wdt_delete(NULL); /* tránh entry TWDT của task đã chết */
        vTaskDelete(NULL);
        return;
    }

    TickType_t wake = xTaskGetTickCount();
    for (;;) {
        /* Chỉ task này có vTaskDelayUntil 10s; 2 task kia chạy theo event/queue. */
        vTaskDelayUntil(&wake, pdMS_TO_TICKS(PCCOM_TELEMETRY_INTERVAL_MS));
        (void)esp_task_wdt_reset();

        if (!time_and_mqtt_ready(ctx)) {
            /* Không đệm offline, không fallback: bỏ nhịp này và chờ nhịp sau. */
            ESP_LOGW(TAG, "bỏ nhịp telemetry: chưa sẵn sàng time/MQTT");
            continue;
        }

        pccom_sample_request_t req = {0};
        if (xQueueSend(ctx->sample_queue, &req, 0) != pdTRUE) {
            ctx->dropped_samples++;
            ctx->queue_overflow++;
            ESP_LOGW(TAG, "q_sample_req đầy, bỏ nhịp lấy mẫu (dropped=%lu)",
                     (unsigned long)ctx->dropped_samples);
        }
    }
}

void pccom_ingestion_task(void *arg)
{
    pccom_context_t *ctx = (pccom_context_t *)arg;
    if (ctx == NULL) {
        (void)esp_task_wdt_delete(NULL); /* tránh entry TWDT của task đã chết */
        vTaskDelete(NULL);
        return;
    }

    const pccom_config_t *cfg = ctx->cfg;
    uint8_t device_key[32];
    if (pccom_copy_device_key(cfg, device_key) != ESP_OK) {
        ESP_LOGE(TAG, "không đọc được device key; ingestion dừng");
        (void)esp_task_wdt_delete(NULL); /* tránh entry TWDT của task đã chết */
        vTaskDelete(NULL);
        return;
    }

    pccom_sensor_state_t sensors;
    pccom_sensors_state_init(&sensors);
    ESP_LOGI(TAG, "sensor state: occupancy=%d mask=0x%02x lux_valid=%d bh1750_ok=%d",
             (int)sensors.occupancy.present,
             (unsigned int)sensors.occupancy.positions_mask,
             (int)sensors.lux_valid, (int)sensors.bh1750_ok);

    char telemetry_topic[PCCOM_TOPIC_MAX];
    char alert_topic[PCCOM_TOPIC_MAX];
    build_topic(cfg, "telemetry", telemetry_topic);
    build_topic(cfg, "alerts", alert_topic);

    pccom_sample_request_t req;
    for (;;) {
        (void)esp_task_wdt_reset();

        /* Drain GPIO at a fixed cadence even between 10s telemetry samples so a
         * vehicle enter/exit alert is not delayed by the telemetry interval. */
        const uint32_t now_ms = monotonic_ms();
        pccom_vehicle_event_t event;
        while (pccom_sensors_drain_gpio(&sensors, now_ms, &event)) {
            publish_vehicle_event(ctx, cfg, device_key, alert_topic, &sensors,
                                  event);
        }

        if (xQueueReceive(ctx->sample_queue, &req, pdMS_TO_TICKS(PCCOM_SENSOR_POLL_MS)) != pdTRUE) {
            continue;
        }

        pccom_sensors_read_lux(&sensors, monotonic_ms());

        uint32_t sequence = 0;
        if (pccom_nvs_next_sequence(&sequence) != ESP_OK) {
            ESP_LOGE(TAG, "không tăng được sequence");
            continue;
        }

        char correlation_id[37];
        char ts_ms[21];
        char signature[65];
        pccom_new_uuid4(correlation_id);
        if (!pccom_epoch_ms(ts_ms)) {
            /* SNTP đã sync ở bước trước nên ts_ms/source_time là epoch thật. */
            ESP_LOGE(TAG, "không lấy được epoch ms");
            continue;
        }

        const float voltage = 220.0f - 2.0f + jitter_tenths(40);
        const float power = 48.0f + jitter_tenths(50);
        const float current = power / voltage;
        const float temperature = 47.0f - 1.0f + jitter_tenths(20);

        pccom_sensor_snapshot_t snapshot;
        snapshot_sensors(&sensors, &snapshot);

        char rendered[PCCOM_PAYLOAD_MAX];
        const int written = pccom_render_telemetry_json(
            cfg->device_id, correlation_id, sequence, (int64_t)time(NULL),
            power, 125.40f + (float)sequence * 0.01f, voltage, current, 0.95f,
            temperature, sensors.lux, &snapshot, rendered, sizeof(rendered));
        if (written < 0 || (size_t)written >= sizeof(rendered)) {
            ESP_LOGE(TAG, "payload vượt quá %d bytes", PCCOM_PAYLOAD_MAX - 1);
            continue;
        }

        if (pccom_sign_message(device_key, telemetry_topic, correlation_id,
                               ts_ms, rendered, signature) != ESP_OK) {
            continue;
        }

        pccom_publish_item_t item;
        memset(&item, 0, sizeof(item));
        strncpy(item.topic, telemetry_topic, sizeof(item.topic) - 1);
        strncpy(item.payload, rendered, sizeof(item.payload) - 1);
        strncpy(item.correlation_id, correlation_id, sizeof(item.correlation_id) - 1);
        strncpy(item.ts_ms, ts_ms, sizeof(item.ts_ms) - 1);
        strncpy(item.signature, signature, sizeof(item.signature) - 1);
        item.qos = PCCOM_MQTT_QOS;
        item.retain = 0;

        if (enqueue_publish(ctx, &item)) {
            ESP_LOGI(TAG, "đã xếp telemetry seq=%" PRIu32 " topic=%s",
                     sequence, telemetry_topic);
        } else {
            ESP_LOGW(TAG, "telemetry seq=%" PRIu32 " bị drop do queue đầy",
                     sequence);
        }
    }
}
