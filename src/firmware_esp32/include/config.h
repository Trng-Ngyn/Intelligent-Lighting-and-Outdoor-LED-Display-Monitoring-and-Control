#ifndef CONFIG_H
#define CONFIG_H

#include <Arduino.h>

// ==========================================
// 1. DEVICE IDENTIFICATION (RFP LGT 01)
// ==========================================
#define TENANT_ID          "PCCOM_CORP"
#define SITE_ID            "SITE_01"
#define ASSET_ID           "LGT_NODE_001"
#define FIRMWARE_VERSION   "v1.0.0-pilot"
#define HARDWARE_MODEL     "ESP32-D4i-Zhaga-Controller"

// ==========================================
// 2. NETWORK & MQTT BROKER CONFIG
// ==========================================
#define WIFI_SSID          "Your_WiFi_SSID"
#define WIFI_PASSWORD      "Your_WiFi_Password"

#define MQTT_BROKER        "broker.emqx.io" // Hoặc IP máy chủ Cloud / LAN
#define MQTT_PORT          1883
#define MQTT_CLIENT_ID     "ESP32_LGT_001"
#define MQTT_USER          ""
#define MQTT_PASS          ""

// MQTT TOPICS (Annex A - Figure 1 & 2)
#define TOPIC_TELEMETRY    "pccom/lighting/" SITE_ID "/" ASSET_ID "/telemetry"
#define TOPIC_HEARTBEAT    "pccom/lighting/" SITE_ID "/" ASSET_ID "/heartbeat"
#define TOPIC_COMMAND      "pccom/lighting/" SITE_ID "/" ASSET_ID "/command"
#define TOPIC_RESULT       "pccom/lighting/" SITE_ID "/" ASSET_ID "/result"

// ==========================================
// 3. HARDWARE PINOUT MAPPING
// ==========================================
#define PIN_PWM_DIMMING    18   // PWM logic 3.3V -> PWM-to-0-10V converter
#define PIN_RELAY_POWER    23   // Rơ-le cắt nguồn an toàn độc lập
#define PIN_STATUS_LED     2    // Đèn LED báo trạng thái mạng / lỗi
#define PIN_TEMP_SENSOR    35   // ADC1: NTC analog (mạch phân áp; phải cấu hình đúng thông số NTC)
#define PIN_LDR_LUX        34   // Cảm biến quang trở Analog (Hoặc I2C BH1750 SDA 21, SCL 22)

// ==========================================
// 4. TIMING & THRESHOLDS (RFP Section 2 & 7)
// ==========================================
#define TELEMETRY_INTERVAL_MS   60000UL  // 60s chu kỳ gửi telemetry
#define HEARTBEAT_INTERVAL_MS   30000UL  // 30s gửi nhịp tim sống
#define OFFLINE_FALLBACK_SEC    300      // 300s (5 phút) mất MQTT -> chuyển fallback nội bộ
#define MAX_TEMPERATURE_DERATE  75.0f    // Trên 75°C giảm công suất theo hệ số 0.8
#define MAX_TEMPERATURE_CUTOFF  90.0f    // Trên 90°C ngắt rơ-le khẩn cấp

// ==========================================
// 5. OUTPUT / SENSOR CONFIGURATION
// ==========================================
#define LIGHTING_OUTPUT_BACKEND_PWM_0_10V  1
#define LIGHTING_OUTPUT_BACKEND_DALI       2
// Chọn PWM-to-0-10V làm backend mặc định khi chưa xác nhận module DALI cụ thể.
#define LIGHTING_OUTPUT_BACKEND           LIGHTING_OUTPUT_BACKEND_PWM_0_10V
#define PWM_OUTPUT_FREQUENCY_HZ            5000UL
#define PWM_OUTPUT_RESOLUTION_BITS         12
#define PWM_OUTPUT_CHANNEL                 0
#define RELAY_ACTIVE_LEVEL                 HIGH
#define RELAY_INACTIVE_LEVEL               LOW

// NTC mặc định minh họa: 10kΩ @25°C, Beta 3950, điện trở cố định 10kΩ.
// Chỉ bật sau khi xác nhận đúng datasheet và topology mạch phân áp.
#define NTC_SENSOR_CONFIGURED              0
#define NTC_FIXED_RESISTOR_OHMS             10000.0f
#define NTC_R25_OHMS                        10000.0f
#define NTC_BETA_KELVIN                     3950.0f
#define NTC_TO_GROUND                       1
#define NTC_VREF_VOLTS                      3.3f

#endif // CONFIG_H
