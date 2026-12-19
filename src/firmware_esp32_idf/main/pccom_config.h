/* Cấu hình dùng chung cho firmware ESP-IDF S2.
 * Mọi giá trị nhạy cảm (mật khẩu WiFi, CA/cert/key, master secret) chỉ được
 * đọc từ NVS sau khi provisioning; không giá trị nào nằm trong source/binary. */
#ifndef PCCOM_CONFIG_H
#define PCCOM_CONFIG_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/queue.h"
#include "freertos/task.h"

#define PCCOM_NVS_PARTITION "nvs"
#define PCCOM_NVS_NAMESPACE "pccom_cfg"
#define PCCOM_RUNTIME_NAMESPACE "pccom_rt"

#define PCCOM_ID_MAX 65
#define PCCOM_HOST_MAX 129
#define PCCOM_SSID_MAX 33
#define PCCOM_PASS_MAX 65
#define PCCOM_PEM_MAX 4096
#define PCCOM_SECRET_MAX 256
#define PCCOM_TOPIC_MAX 256
#define PCCOM_PAYLOAD_MAX 1024

#define PCCOM_TELEMETRY_INTERVAL_MS 10000
#define PCCOM_MQTT_KEEPALIVE_SEC 15
#define PCCOM_MQTT_QOS 1
#define PCCOM_WILL_DELAY_SEC 0

/* S3 hardening: watchdog 30s đủ cho 3 task feed; time/provisioning có timeout
 * để không bao giờ treo vĩnh viễn chờ SNTP hoặc UART. Mỗi lần thử mạng phải
 * ngắn hơn TWDT; tổng ngân sách WiFi+SNTP vẫn là 120s. */
#define PCCOM_WDT_TIMEOUT_MS 30000
#define PCCOM_NET_ATTEMPT_TIMEOUT_MS 25000
#define PCCOM_NET_WAIT_TIMEOUT_MS 120000

/* Backoff kết nối lại: 1s -> 30s, có jitter để tránh đồng bộ hóa thiết bị. */
#define PCCOM_BACKOFF_MIN_MS 1000
#define PCCOM_BACKOFF_MAX_MS 30000
#define PCCOM_BACKOFF_JITTER_MS 500

/* Lab phát cert broker cho CN này; khi broker được gọi bằng IP vẫn verify hostname. */
#define PCCOM_CERT_COMMON_NAME "mqtt.dev.pccom.test"
#define PCCOM_MQTT_TASK_NAME "mqtt_task"  /* tên task của esp-mqtt trong IDF 5.4 */
#define PCCOM_PROVISION_IDLE_TIMEOUT_MS 120000
#define PCCOM_PROVISION_VERSION 1u

#define PCCOM_POLL_TICK_MS 1000
#define PCCOM_WIFI_RETRY_MS 10000
#define PCCOM_SNTP_RETRY_MS 30000
#define PCCOM_STATS_LOG_MS 60000

#define PCCOM_WIFI_CONNECTED_BIT BIT0
#define PCCOM_SNTP_SYNCED_BIT BIT1
#define PCCOM_MQTT_CONNECTED_BIT BIT2

#define PCCOM_SAMPLE_QUEUE_LEN 4
#define PCCOM_PUBLISH_QUEUE_LEN 8

/* W6 sensors. Defaults target the common ESP32-WROOM-32 devkit wiring; change
 * here (or provision later) before flashing a different board.
 *
 * - I2C BH1750: SDA=21, SCL=22, address 0x23 (ADDR pin low).
 * - Hall A3144 / reed switch: active-low, internal pull-up, one GPIO per
 *   position. GPIO34-39 are avoided because they have no internal pull-up.
 * - GPIO16/17 stay reserved for the provisioning UART. */
#define PCCOM_I2C_PORT 0
#define PCCOM_I2C_SDA_GPIO 21
#define PCCOM_I2C_SCL_GPIO 22
#define PCCOM_BH1750_I2C_ADDR 0x23
#define PCCOM_BH1750_I2C_HZ 100000
#define PCCOM_BH1750_RETRY_MS 5000

#define PCCOM_VEHICLE_POSITION_COUNT 2
#define PCCOM_VEHICLE_GPIO_POS1 27
#define PCCOM_VEHICLE_GPIO_POS2 26
#define PCCOM_VEHICLE_GPIO_POS3 25
#define PCCOM_VEHICLE_GPIO_POS4 33
#define PCCOM_VEHICLE_ACTIVE_LEVEL 0
/* W8 demo tuning: debounce chống dội tiếp điểm Hall/Reed; poll cadence quyết định
 * độ trễ phát hiện cạnh khi không có thêm ISR edge. Giảm poll để phản hồi nhanh,
 * tăng debounce nếu môi trường sa bàn rung/nhiễu cơ học. */
#define PCCOM_VEHICLE_DEBOUNCE_MS 40
#define PCCOM_SENSOR_POLL_MS 20
#define PCCOM_GPIO_QUEUE_LEN 16

/* DIM actuator defaults for the W6 devkit. PWM drives the light driver and a
 * relay GPIO mirrors on/off so a simple relay board also works. Both are plain
 * numbers here: the ESP-IDF LEDC types stay inside pccom_actuator_esp.c so this
 * header remains usable by host code. */
#define PCCOM_ACTUATOR_PWM_GPIO 32
#define PCCOM_ACTUATOR_RELAY_GPIO 23
#define PCCOM_ACTUATOR_PWM_FREQ_HZ 5000
#define PCCOM_ACTUATOR_PWM_RESOLUTION_BITS 10
#define PCCOM_ACTUATOR_RELAY_ACTIVE_HIGH 1

/* One GPIO edge captured by the ISR and drained by the ingestion task. The
 * ISR only records position/level/time; debounce and event rules run outside
 * the ISR. tick_ms is derived from the FreeRTOS tick (1 ms in this project). */
typedef struct {
    uint8_t position;
    uint8_t level;
    uint32_t tick_ms;
} pccom_gpio_event_t;

typedef struct {
    char site_id[PCCOM_ID_MAX];
    char device_type[PCCOM_ID_MAX];
    char device_id[PCCOM_ID_MAX];
    char client_id[PCCOM_ID_MAX];
    char broker_host[PCCOM_HOST_MAX];
    uint16_t broker_port;
    char wifi_ssid[PCCOM_SSID_MAX];
    char wifi_pass[PCCOM_PASS_MAX];

    char *ca_pem;
    size_t ca_len;
    char *cert_pem;
    size_t cert_len;
    char *key_pem;
    size_t key_len;

    /* Device key 32 byte đã được DẪN XUẤT TRÊN HOST. Firmware không nhận và
     * không lưu master secret; không bao giờ in giá trị này ra log. */
    uint8_t device_key[32];
    bool has_device_key;
} pccom_config_t;

/* Tín hiệu nhịp 10s từ Telemetry task tới Ingestion task. */
typedef struct {
    uint8_t reserved;
} pccom_sample_request_t;

/* Một bản tin do Ingestion tạo, Network Manager là nơi duy nhất publish. */
typedef struct {
    char topic[PCCOM_TOPIC_MAX];
    char payload[PCCOM_PAYLOAD_MAX];
    char correlation_id[37];
    char ts_ms[21];
    char signature[65];
    uint8_t qos;
    uint8_t retain;
} pccom_publish_item_t;

typedef struct {
    const pccom_config_t *cfg;
    QueueHandle_t sample_queue;
    QueueHandle_t publish_queue;
    QueueHandle_t gpio_queue;
    EventGroupHandle_t events;

    /* Bộ đếm vận hành để log định kỳ, không dùng cho logic nghiệp vụ. */
    volatile uint32_t dropped_samples;
    volatile uint32_t dropped_publishes;
    volatile uint32_t published;
    volatile uint32_t publish_failures;
    volatile uint32_t net_retries;
    volatile uint32_t reconnect_count;
    volatile uint32_t queue_overflow;

    /* Handle để log stack high-water của 3 task ứng dụng mỗi 60s. */
    TaskHandle_t net_task;
    TaskHandle_t ingest_task;
    TaskHandle_t tele_task;
} pccom_context_t;

void pccom_config_free(pccom_config_t *cfg);
bool pccom_config_is_valid(const pccom_config_t *cfg);

#endif /* PCCOM_CONFIG_H */
