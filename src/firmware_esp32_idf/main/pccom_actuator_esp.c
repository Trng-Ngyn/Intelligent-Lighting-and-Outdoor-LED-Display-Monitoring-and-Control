#include "pccom_actuator_esp.h"

#include "driver/gpio.h"
#include "driver/ledc.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"

#include "pccom_config.h"

static const char *TAG = "pccom-actuator";

#define PCCOM_LEDC_MODE LEDC_LOW_SPEED_MODE
#define PCCOM_LEDC_TIMER LEDC_TIMER_0
#define PCCOM_LEDC_CHANNEL LEDC_CHANNEL_0
#define PCCOM_LEDC_RESOLUTION LEDC_TIMER_10_BIT
#define PCCOM_LEDC_MAX_DUTY ((1u << PCCOM_ACTUATOR_PWM_RESOLUTION_BITS) - 1u)

static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static pccom_actuator_state_t s_state;
static bool s_ready = false;

static uint32_t percent_to_duty(uint8_t pct)
{
    return ((uint32_t)pct * PCCOM_LEDC_MAX_DUTY) / 100u;
}

static esp_err_t configure_ledc(void)
{
    const ledc_timer_config_t timer = {
        .speed_mode = PCCOM_LEDC_MODE,
        .duty_resolution = PCCOM_LEDC_RESOLUTION,
        .timer_num = PCCOM_LEDC_TIMER,
        .freq_hz = PCCOM_ACTUATOR_PWM_FREQ_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    esp_err_t err = ledc_timer_config(&timer);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "ledc_timer_config failed: %s", esp_err_to_name(err));
        return err;
    }

    const ledc_channel_config_t channel = {
        .gpio_num = PCCOM_ACTUATOR_PWM_GPIO,
        .speed_mode = PCCOM_LEDC_MODE,
        .channel = PCCOM_LEDC_CHANNEL,
        .intr_type = LEDC_INTR_DISABLE,
        .timer_sel = PCCOM_LEDC_TIMER,
        .duty = 0,
        .hpoint = 0,
    };
    err = ledc_channel_config(&channel);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "ledc_channel_config failed: %s", esp_err_to_name(err));
    }
    return err;
}

static esp_err_t configure_relay(void)
{
    gpio_config_t cfg = {
        .pin_bit_mask = 1ULL << PCCOM_ACTUATOR_RELAY_GPIO,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    esp_err_t err = gpio_config(&cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "relay gpio_config failed: %s", esp_err_to_name(err));
        return err;
    }
    const int off = PCCOM_ACTUATOR_RELAY_ACTIVE_HIGH ? 0 : 1;
    return gpio_set_level((gpio_num_t)PCCOM_ACTUATOR_RELAY_GPIO, off);
}

esp_err_t pccom_actuator_init(void)
{
    pccom_actuator_state_t initial;
    pccom_actuator_state_init(&initial);

    esp_err_t err = configure_ledc();
    if (err != ESP_OK) {
        return err;
    }
    err = configure_relay();
    if (err != ESP_OK) {
        return err;
    }

    portENTER_CRITICAL(&s_lock);
    s_state = initial;
    s_state.valid = true;
    s_ready = true;
    portEXIT_CRITICAL(&s_lock);

    ESP_LOGI(TAG, "actuator ready: pwm_gpio=%d relay_gpio=%d freq=%dHz",
             PCCOM_ACTUATOR_PWM_GPIO, PCCOM_ACTUATOR_RELAY_GPIO,
             PCCOM_ACTUATOR_PWM_FREQ_HZ);
    return ESP_OK;
}

esp_err_t pccom_actuator_set(uint8_t pct)
{
    if (pct > 100) {
        pct = 100;
    }
    if (!s_ready) {
        return ESP_ERR_INVALID_STATE;
    }

    esp_err_t err = ledc_set_duty(PCCOM_LEDC_MODE, PCCOM_LEDC_CHANNEL,
                                  percent_to_duty(pct));
    if (err == ESP_OK) {
        err = ledc_update_duty(PCCOM_LEDC_MODE, PCCOM_LEDC_CHANNEL);
    }
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "set pwm duty failed: %s", esp_err_to_name(err));
        return err;
    }

    const bool relay_on = pct > 0;
    const int relay_level =
        PCCOM_ACTUATOR_RELAY_ACTIVE_HIGH ? (relay_on ? 1 : 0) : (relay_on ? 0 : 1);
    err = gpio_set_level((gpio_num_t)PCCOM_ACTUATOR_RELAY_GPIO, relay_level);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "set relay failed: %s", esp_err_to_name(err));
        return err;
    }

    portENTER_CRITICAL(&s_lock);
    pccom_actuator_state_apply(&s_state, pct);
    portEXIT_CRITICAL(&s_lock);

    ESP_LOGI(TAG, "actuator commanded dimming=%u%% relay=%s", (unsigned)pct,
             relay_on ? "on" : "off");
    return ESP_OK;
}

void pccom_actuator_get(pccom_actuator_state_t *out)
{
    if (out == NULL) {
        return;
    }
    portENTER_CRITICAL(&s_lock);
    *out = s_state;
    portEXIT_CRITICAL(&s_lock);
}
