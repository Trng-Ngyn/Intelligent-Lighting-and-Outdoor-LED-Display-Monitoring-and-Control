#include "pccom_sensors.h"

#include <stdint.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "freertos/task.h"

static const char *TAG = "pccom-sensors";

#if PCCOM_VEHICLE_POSITION_COUNT > PCCOM_VEHICLE_MAX_POSITIONS
#error "PCCOM_VEHICLE_POSITION_COUNT vượt quá PCCOM_VEHICLE_MAX_POSITIONS"
#endif

#define PCCOM_BH1750_CMD_POWER_ON 0x01u
#define PCCOM_BH1750_CMD_CONT_H_RES 0x10u
#define PCCOM_BH1750_I2C_TIMEOUT_MS 100

static QueueHandle_t s_gpio_queue;
static i2c_master_bus_handle_t s_i2c_bus;
static i2c_master_dev_handle_t s_bh1750;
static bool s_gpio_ready[PCCOM_VEHICLE_MAX_POSITIONS];

/* Keep the pin table in one place; only the first POSITION_COUNT entries are
 * initialized. The remaining entries are ignored. */
static const int s_position_gpio[PCCOM_VEHICLE_MAX_POSITIONS] = {
    PCCOM_VEHICLE_GPIO_POS1,
    PCCOM_VEHICLE_GPIO_POS2,
    PCCOM_VEHICLE_GPIO_POS3,
    PCCOM_VEHICLE_GPIO_POS4,
};

static void gpio_isr_handler(void *arg)
{
    const uint32_t position = (uint32_t)(uintptr_t)arg;
    if (position >= PCCOM_VEHICLE_POSITION_COUNT || s_gpio_queue == NULL) {
        return;
    }

    pccom_gpio_event_t event = {
        .position = (uint8_t)position,
        .level = (uint8_t)gpio_get_level((gpio_num_t)s_position_gpio[position]),
        .tick_ms = (uint32_t)(xTaskGetTickCountFromISR() * portTICK_PERIOD_MS),
    };
    BaseType_t woken = pdFALSE;
    (void)xQueueSendFromISR(s_gpio_queue, &event, &woken);
    if (woken == pdTRUE) {
        portYIELD_FROM_ISR();
    }
}

static esp_err_t init_gpio(void)
{
    esp_err_t err = gpio_install_isr_service(0);
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        ESP_LOGE(TAG, "gpio_install_isr_service failed: %s", esp_err_to_name(err));
        return err;
    }

    for (uint32_t i = 0; i < PCCOM_VEHICLE_POSITION_COUNT; ++i) {
        const gpio_num_t pin = (gpio_num_t)s_position_gpio[i];
        const gpio_config_t config = {
            .pin_bit_mask = 1ULL << pin,
            .mode = GPIO_MODE_INPUT,
            .pull_up_en = GPIO_PULLUP_ENABLE,
            .pull_down_en = GPIO_PULLDOWN_DISABLE,
            .intr_type = GPIO_INTR_ANYEDGE,
        };
        err = gpio_config(&config);
        if (err == ESP_OK) {
            err = gpio_isr_handler_add(pin, gpio_isr_handler,
                                       (void *)(uintptr_t)i);
        }
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "không cấu hình được Hall/Reed GPIO%d: %s",
                     (int)pin, esp_err_to_name(err));
            s_gpio_ready[i] = false;
            continue;
        }
        s_gpio_ready[i] = true;
        ESP_LOGI(TAG, "Hall/Reed vị trí %lu dùng GPIO%d (active-low, pull-up)",
                 (unsigned long)(i + 1), (int)pin);
    }
    return ESP_OK;
}

static esp_err_t configure_bh1750(void)
{
    if (s_bh1750 == NULL) {
        return ESP_ERR_INVALID_STATE;
    }

    const uint8_t power_on = PCCOM_BH1750_CMD_POWER_ON;
    esp_err_t err = i2c_master_transmit(s_bh1750, &power_on, 1,
                                        PCCOM_BH1750_I2C_TIMEOUT_MS);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "BH1750 power-on NACK: %s", esp_err_to_name(err));
        return err;
    }
    vTaskDelay(pdMS_TO_TICKS(10));

    const uint8_t continuous = PCCOM_BH1750_CMD_CONT_H_RES;
    err = i2c_master_transmit(s_bh1750, &continuous, 1,
                              PCCOM_BH1750_I2C_TIMEOUT_MS);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "BH1750 continuous-mode NACK: %s", esp_err_to_name(err));
        return err;
    }
    vTaskDelay(pdMS_TO_TICKS(180));
    ESP_LOGI(TAG, "BH1750 sẵn sàng tại 0x%02x (continuous H-res)",
             PCCOM_BH1750_I2C_ADDR);
    return ESP_OK;
}

static esp_err_t init_i2c(void)
{
    esp_err_t err = ESP_OK;
    if (s_i2c_bus == NULL) {
        i2c_master_bus_config_t bus_config = {
            .i2c_port = PCCOM_I2C_PORT,
            .sda_io_num = PCCOM_I2C_SDA_GPIO,
            .scl_io_num = PCCOM_I2C_SCL_GPIO,
            .clk_source = I2C_CLK_SRC_DEFAULT,
            .glitch_ignore_cnt = 7,
            .flags.enable_internal_pullup = true,
        };
        err = i2c_new_master_bus(&bus_config, &s_i2c_bus);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "không tạo được I2C bus SDA=%d SCL=%d: %s",
                     PCCOM_I2C_SDA_GPIO, PCCOM_I2C_SCL_GPIO,
                     esp_err_to_name(err));
            s_i2c_bus = NULL;
            return err;
        }
    }

    if (s_bh1750 == NULL) {
        i2c_device_config_t device_config = {
            .dev_addr_length = I2C_ADDR_BIT_LEN_7,
            .device_address = PCCOM_BH1750_I2C_ADDR,
            .scl_speed_hz = PCCOM_BH1750_I2C_HZ,
        };
        err = i2c_master_bus_add_device(s_i2c_bus, &device_config, &s_bh1750);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "không thêm được BH1750 vào I2C bus: %s",
                     esp_err_to_name(err));
            s_bh1750 = NULL;
            return err;
        }
    }

    err = configure_bh1750();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "BH1750 chưa phản hồi; sẽ thử lại mỗi %dms",
                 PCCOM_BH1750_RETRY_MS);
    }
    return err;
}

esp_err_t pccom_sensors_init(QueueHandle_t gpio_queue)
{
    if (gpio_queue == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    s_gpio_queue = gpio_queue;

    (void)init_gpio();
    (void)init_i2c();
    return ESP_OK;
}

void pccom_sensors_state_init(pccom_sensor_state_t *state)
{
    if (state == NULL) {
        return;
    }
    memset(state, 0, sizeof(*state));
    pccom_occupancy_init(&state->occupancy);
    state->bh1750_ok = s_bh1750 != NULL;

    uint8_t initial_mask = 0;
    for (uint32_t i = 0; i < PCCOM_VEHICLE_MAX_POSITIONS; ++i) {
        bool active = false;
        if (i < PCCOM_VEHICLE_POSITION_COUNT && s_gpio_ready[i]) {
            const int level = gpio_get_level((gpio_num_t)s_position_gpio[i]);
            active = (level == PCCOM_VEHICLE_ACTIVE_LEVEL);
        }
        pccom_debounce_init(&state->debounce[i], active);
        if (active) {
            initial_mask = (uint8_t)(initial_mask | (1u << i));
        }
    }
    /* A vehicle already parked at boot is reflected in telemetry, but no
     * VEHICLE_ENTER alert is emitted because there is no observed edge. */
    (void)pccom_occupancy_update(&state->occupancy, initial_mask);
    state->enter_count = state->occupancy.enter_count;
    state->exit_count = state->occupancy.exit_count;
}

void pccom_sensors_read_lux(pccom_sensor_state_t *state, uint32_t now_ms)
{
    if (state == NULL) {
        return;
    }

    if (s_bh1750 == NULL) {
        if ((uint32_t)(now_ms - state->last_bh1750_retry_ms) <
            PCCOM_BH1750_RETRY_MS) {
            state->lux_valid = false;
            return;
        }
        state->last_bh1750_retry_ms = now_ms;
        (void)init_i2c();
        state->bh1750_ok = s_bh1750 != NULL;
        if (!state->bh1750_ok) {
            state->lux_valid = false;
            return;
        }
    }

    if (!state->bh1750_ok) {
        if ((uint32_t)(now_ms - state->last_bh1750_retry_ms) <
            PCCOM_BH1750_RETRY_MS) {
            return;
        }
        state->last_bh1750_retry_ms = now_ms;
        if (configure_bh1750() != ESP_OK) {
            state->lux_valid = false;
            return;
        }
        state->bh1750_ok = true;
    }

    uint8_t raw_bytes[2] = {0, 0};
    esp_err_t err = i2c_master_receive(s_bh1750, raw_bytes, sizeof(raw_bytes),
                                       PCCOM_BH1750_I2C_TIMEOUT_MS);
    if (err != ESP_OK) {
        state->bh1750_ok = false;
        state->lux_valid = false;
        ESP_LOGW(TAG, "đọc BH1750 failed: %s; giữ lux hợp lệ cuối",
                 esp_err_to_name(err));
        return;
    }

    const uint16_t raw = (uint16_t)(((uint16_t)raw_bytes[0] << 8) | raw_bytes[1]);
    float lux = 0.0f;
    if (!pccom_bh1750_raw_to_lux(raw, &lux)) {
        state->lux_valid = false;
        ESP_LOGW(TAG, "BH1750 trả 0xFFFF (quá sáng/lỗi); mẫu không hợp lệ");
        return;
    }
    state->lux = lux;
    state->lux_valid = true;
}

bool pccom_sensors_poll_gpio(pccom_sensor_state_t *state, uint32_t now_ms,
                             pccom_vehicle_event_t *event)
{
    if (state == NULL || event == NULL) {
        return false;
    }

    /* Drain queued ISR edges first. They carry the precise edge timestamp, but
     * they are only samples of raw level; promotion still happens below. */
    if (s_gpio_queue != NULL) {
        pccom_gpio_event_t gpio_event;
        while (xQueueReceive(s_gpio_queue, &gpio_event, 0) == pdTRUE) {
            if (gpio_event.position >= PCCOM_VEHICLE_POSITION_COUNT ||
                !s_gpio_ready[gpio_event.position]) {
                continue;
            }
            bool ignored = false;
            (void)pccom_debounce_update(
                &state->debounce[gpio_event.position],
                gpio_event.level == PCCOM_VEHICLE_ACTIVE_LEVEL,
                gpio_event.tick_ms, PCCOM_VEHICLE_DEBOUNCE_MS, &ignored);
        }
    }

    /* Sample every configured pin. This is what promotes a level that changed
     * once and stayed there, and it also recovers from a dropped ISR edge. */
    bool changed = false;
    for (uint32_t i = 0; i < PCCOM_VEHICLE_POSITION_COUNT; ++i) {
        if (!s_gpio_ready[i]) {
            continue;
        }
        const int level = gpio_get_level((gpio_num_t)s_position_gpio[i]);
        bool position_changed = false;
        (void)pccom_debounce_update(
            &state->debounce[i], level == PCCOM_VEHICLE_ACTIVE_LEVEL, now_ms,
            PCCOM_VEHICLE_DEBOUNCE_MS, &position_changed);
        changed = changed || position_changed;
    }

    /* Also tick positions whose pin failed to initialize so a config/test
     * state does not stay stuck in a candidate level. */
    for (uint32_t i = 0; i < PCCOM_VEHICLE_POSITION_COUNT; ++i) {
        if (s_gpio_ready[i]) {
            continue;
        }
        const bool before = state->debounce[i].stable_active;
        (void)pccom_debounce_tick(&state->debounce[i], now_ms,
                                  PCCOM_VEHICLE_DEBOUNCE_MS);
        if (state->debounce[i].stable_active != before) {
            changed = true;
        }
    }

    if (!changed) {
        return false;
    }

    uint8_t mask = 0;
    for (uint32_t i = 0; i < PCCOM_VEHICLE_POSITION_COUNT; ++i) {
        if (state->debounce[i].stable_active) {
            mask = (uint8_t)(mask | (1u << i));
        }
    }

    const pccom_vehicle_event_t transition =
        pccom_occupancy_update(&state->occupancy, mask);
    if (transition == PCCOM_VEHICLE_EVENT_NONE) {
        return false;
    }

    state->enter_count = state->occupancy.enter_count;
    state->exit_count = state->occupancy.exit_count;
    state->last_event_ms = now_ms;
    *event = transition;
    return true;
}

bool pccom_sensors_drain_gpio(pccom_sensor_state_t *state, uint32_t now_ms,
                              pccom_vehicle_event_t *event)
{
    return pccom_sensors_poll_gpio(state, now_ms, event);
}

const char *pccom_vehicle_event_name(pccom_vehicle_event_t event)
{
    switch (event) {
    case PCCOM_VEHICLE_EVENT_ENTER:
        return "VEHICLE_ENTER";
    case PCCOM_VEHICLE_EVENT_EXIT:
        return "VEHICLE_EXIT";
    default:
        return "NONE";
    }
}

uint8_t pccom_sensors_first_active_position(const pccom_sensor_state_t *state)
{
    if (state == NULL) {
        return 0;
    }
    for (uint8_t i = 0; i < PCCOM_VEHICLE_POSITION_COUNT; ++i) {
        if ((state->occupancy.positions_mask & (1u << i)) != 0) {
            return (uint8_t)(i + 1);
        }
    }
    return 0;
}
