#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <time.h>
#include <math.h>
#include <string>
#include <string.h>
#include "config.h"
#include "data_contract.h"
#include "lighting_control/thermal_engine.h"
#include "lighting_control/offline_fallback_manager.h"
#include "lighting_control/safety_supervisor.h"
#include "lighting_control/ntc_thermistor.h"
#include "lighting_control/output/lighting_output.h"
#include "lighting_control/output/esp32_pwm_010v_output.h"
#include "lighting_control/output/pwm_fade_controller.h"

using namespace lighting;

WiFiClient espClient;
PubSubClient mqttClient(espClient);

#if LIGHTING_OUTPUT_BACKEND == LIGHTING_OUTPUT_BACKEND_PWM_0_10V
Esp32Pwm010VOutput pwmOutput(PIN_PWM_DIMMING, PWM_OUTPUT_CHANNEL,
                             PWM_OUTPUT_FREQUENCY_HZ, PWM_OUTPUT_RESOLUTION_BITS);
LightingOutputManager outputManager(OutputMode::PWM_0_10V, &pwmOutput, nullptr);
#else
// Fail-closed: chưa có driver DALI module-specific nên không giả lập giao tiếp DALI.
class UnavailableDaliOutput : public ILightingOutput {
public:
    bool begin() override { return false; }
    bool setBrightness(float) override { return false; }
    bool emergencyOff() override { return false; }
    const char* name() const override { return "DALI_ADAPTER_NOT_CONFIGURED"; }
};
UnavailableDaliOutput daliOutput;
LightingOutputManager outputManager(OutputMode::DALI, nullptr, &daliOutput);
#endif

ThermalDeratingEngine thermalEngine(MAX_TEMPERATURE_DERATE,
                                    MAX_TEMPERATURE_CUTOFF, 0.8f, 300000UL);
OfflineFallbackManager offlineFallback(OFFLINE_FALLBACK_SEC * 1000UL,
                                       50.0f, 80.0f, 120000UL);
SafetySupervisor safetySupervisor(30.0f, OFFLINE_FALLBACK_SEC);
PwmFadeController pwmFade;
NtcConfig ntcConfig;

uint8_t current_brightness = 0;       // Mức lệnh PWM gần nhất, không phải đo quang học.
uint8_t requested_brightness = 0;
uint8_t last_nonzero_brightness = 50;
bool has_requested_brightness = false;
bool is_powered = false;
bool output_backend_ready = false;
uint32_t message_sequence = 0;
unsigned long last_telemetry_time = 0;
unsigned long last_control_time = 0;
unsigned long last_mqtt_retry_ms = 0;
unsigned long mqtt_disconnected_since_ms = 0;
bool mqtt_disconnect_tracking = false;
float latest_temperature_c = NAN;
bool latest_temperature_valid = false;
float latest_ambient_lux = NAN;
bool latest_ambient_valid = false;

const char* ntp_server = "pool.ntp.org";

unsigned long get_current_epoch() {
    time_t now;
    time(&now);
    return (unsigned long)now;
}

bool get_local_clock(LocalClock& clock_value) {
    const time_t epoch = time(nullptr);
    if (epoch < 1700000000) { clock_value.valid = false; return false; }
    struct tm timeinfo;
    if (localtime_r(&epoch, &timeinfo) == nullptr) { clock_value.valid = false; return false; }
    clock_value.hour = static_cast<uint8_t>(timeinfo.tm_hour);
    clock_value.minute = static_cast<uint8_t>(timeinfo.tm_min);
    clock_value.valid = true;
    return true;
}

bool read_ntc_temperature(float& temperature_c) {
#if NTC_SENSOR_CONFIGURED
    const uint16_t raw = static_cast<uint16_t>(analogRead(PIN_TEMP_SENSOR));
    ntcConfig.fixed_resistor_ohm = NTC_FIXED_RESISTOR_OHMS;
    ntcConfig.ntc_r25_ohm = NTC_R25_OHMS;
    ntcConfig.beta_kelvin = NTC_BETA_KELVIN;
    ntcConfig.v_ref = NTC_VREF_VOLTS;
    ntcConfig.ntc_to_ground = (NTC_TO_GROUND != 0);
    return NtcThermistor::adcToCelsius(raw, ntcConfig, temperature_c);
#else
    (void)temperature_c;
    return false; // Không giả lập nhiệt độ; Safety Supervisor áp dụng chính sách sensor fault.
#endif
}

float read_ambient_lux(bool& valid) {
    const int raw = analogRead(PIN_LDR_LUX);
    valid = true; // ADC LDR khong tu phan biet dut day voi dieu kien toi/sang cuc bien.
    // Chỉ là ước lượng ADC tuyến tính; cần hiệu chuẩn với lux meter khi có BH1750/thiết bị đo.
    return (static_cast<float>(raw) / 4095.0f) * 1000.0f;
}

void set_relay(bool on) {
    digitalWrite(PIN_RELAY_POWER, on ? RELAY_ACTIVE_LEVEL : RELAY_INACTIVE_LEVEL);
    is_powered = on;
}

void publish_command_result(const char* cmd_id, const char* status,
                             const char* reason, int observed_val) {
    StaticJsonDocument<512> doc;
    doc["command_id"] = cmd_id;
    doc["asset_id"] = ASSET_ID;
    doc["device_time"] = get_current_epoch();
    doc["status"] = status;
    doc["reason"] = reason;
    doc["observed_value"] = observed_val;
    doc["evidence_source"] = "OUTPUT_COMMAND_NOT_PHYSICAL_FEEDBACK";
    char buffer[512];
    serializeJson(doc, buffer);
    mqttClient.publish(TOPIC_RESULT, buffer);
}

void handle_incoming_command(char* topic, byte* payload, unsigned int length) {
    (void)topic;
    StaticJsonDocument<1024> doc;
    DeserializationError error = deserializeJson(doc, payload, length);
    if (error) {
        Serial.println("[ERROR] Invalid command JSON");
        return;
    }
    const char* cmd_id = doc["command_id"] | "CMD_UNKNOWN";
    const char* action = doc["action"] | "NONE";
    const int requested_val = doc["requested_value"] | -1;
    const unsigned long expires_at = doc["expires_at"] | 0;
    const unsigned long now_epoch = get_current_epoch();

    if (expires_at == 0 || now_epoch == 0 || now_epoch > expires_at) {
        publish_command_result(cmd_id, "REJECTED", "Missing/invalid/expired command expiry", current_brightness);
        return;
    }
    if (strcmp(action, "DIM") == 0) {
        if (requested_val < 0 || requested_val > 100) {
            publish_command_result(cmd_id, "REJECTED", "Brightness out of range [0-100]", current_brightness);
            return;
        }
        requested_brightness = static_cast<uint8_t>(requested_val);
        has_requested_brightness = true;
        if (requested_brightness > 0) last_nonzero_brightness = requested_brightness;
        publish_command_result(cmd_id, "ACCEPTED_PENDING_SAFETY", "Queued for Safety Supervisor; output is not measured", current_brightness);
    } else if (strcmp(action, "SWITCH") == 0) {
        if (requested_val != 0 && requested_val != 1) {
            publish_command_result(cmd_id, "REJECTED", "SWITCH value must be 0 or 1", current_brightness);
            return;
        }
        requested_brightness = requested_val == 0 ? 0 : last_nonzero_brightness;
        has_requested_brightness = true;
        publish_command_result(cmd_id, "ACCEPTED_PENDING_SAFETY", "Queued for Safety Supervisor; output is not measured", current_brightness);
    } else {
        publish_command_result(cmd_id, "REJECTED", "Unsupported action type", current_brightness);
    }
}

void connect_wifi() {
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    int timeout = 20;
    while (WiFi.status() != WL_CONNECTED && timeout-- > 0) delay(500);
    if (WiFi.status() == WL_CONNECTED) {
        configTime(7 * 3600, 0, ntp_server);
        Serial.printf("[WIFI] Connected: %s\n", WiFi.localIP().toString().c_str());
    } else {
        Serial.println("[WIFI] Not connected; local fallback will be used after timeout.");
    }
}

void reconnect_mqtt() {
    if (WiFi.status() != WL_CONNECTED || mqttClient.connected()) return;
    if (millis() - last_mqtt_retry_ms < 5000UL) return;
    last_mqtt_retry_ms = millis();
    if (mqttClient.connect(MQTT_CLIENT_ID, MQTT_USER, MQTT_PASS)) {
        mqttClient.subscribe(TOPIC_COMMAND);
        mqtt_disconnect_tracking = false;
        digitalWrite(PIN_STATUS_LED, HIGH);
        Serial.println("[MQTT] Connected");
    } else {
        digitalWrite(PIN_STATUS_LED, LOW);
    }
}

void update_mqtt_disconnect_timer() {
    if (mqttClient.connected()) {
        mqtt_disconnect_tracking = false;
        return;
    }
    if (!mqtt_disconnect_tracking) {
        mqtt_disconnected_since_ms = millis();
        mqtt_disconnect_tracking = true;
    }
}

void apply_control_cycle() {
    bool ambient_valid = false;
    latest_ambient_lux = read_ambient_lux(ambient_valid);
    latest_ambient_valid = ambient_valid;
    latest_temperature_valid = read_ntc_temperature(latest_temperature_c);

    LocalClock local_clock;
    const bool rtc_valid = get_local_clock(local_clock);
    const uint32_t disconnected_ms = mqtt_disconnect_tracking ? (millis() - mqtt_disconnected_since_ms) : 0;
    const float disconnected_seconds = disconnected_ms / 1000.0f;
    const AmbientSample ambient = {latest_ambient_lux, latest_ambient_valid};
    ModuleResult offline_result = offlineFallback.evaluate(
        mqttClient.connected(), disconnected_ms, local_clock, ambient, millis());

    const float base_request = has_requested_brightness ? requested_brightness : current_brightness;
    ModuleResult thermal_result = thermalEngine.evaluate(
        latest_temperature_c, latest_temperature_valid, base_request, millis());

    SafetyInput safety_input;
    safety_input.requested_brightness_pct = base_request;
    safety_input.has_requested_brightness = true;
    safety_input.last_valid_brightness_pct = current_brightness;
    safety_input.has_last_valid_brightness = true;
    safety_input.temperature_c = latest_temperature_valid ? latest_temperature_c : 0.0f;
    safety_input.temperature_sensor_valid = latest_temperature_valid;
    safety_input.thermal_shutdown = strcmp(thermal_result.state, "SHUTDOWN") == 0;
    safety_input.thermal_recovery_pending = thermal_result.error_code != nullptr &&
        strcmp(thermal_result.error_code, "THERMAL_RECOVERY_PENDING") == 0;
    safety_input.thermal_derating = strcmp(thermal_result.state, "DERATING") == 0;
    safety_input.ambient_sensor_valid = latest_ambient_valid;
    safety_input.rtc_valid = rtc_valid;
    safety_input.mqtt_connected = mqttClient.connected();
    safety_input.mqtt_disconnected_seconds = disconnected_seconds;
    safety_input.local_schedule_valid = rtc_valid;
    safety_input.dali_bus_ok = true; // Backend đang chọn là PWM-to-0-10V.
    safety_input.dali_controller_ok = true;
    safety_input.fade_controller_ok = true;
    safety_input.boot_state_valid = true;
    safety_input.timestamp = std::to_string(get_current_epoch());

    if (offline_result.has_output && strcmp(offline_result.state, "LOCAL_SCHEDULE") == 0) {
        safety_input.schedule_brightness_pct = offline_result.output_value;
        safety_input.has_schedule_brightness = true;
    }

    SafetyDecision decision = safetySupervisor.evaluate(safety_input);
    if (decision.action == SafetyAction::SHUTDOWN) {
        outputManager.emergencyOff();
        pwmFade.forceOff();
        current_brightness = 0;
        set_relay(false);
        Serial.printf("[SAFETY] SHUTDOWN: %s\n", decision.reason_codes.empty() ? "unknown" : decision.reason_codes[0].c_str());
        return;
    }
    if (!decision.execution_authorized) {
        pwmFade.hold(); // HOLD/REJECT: dừng ramp đang chạy, giữ mức output hiện tại.
        return;
    }

    const float safe_target = decision.final_brightness_pct;
    if (safe_target <= 0.0f) {
        if (fabsf(pwmFade.targetPct()) >= 0.5f) pwmFade.start(0.0f, millis(), 1500UL);
    } else {
        set_relay(true);
        if (fabsf(safe_target - pwmFade.targetPct()) >= 0.5f) {
            pwmFade.start(safe_target, millis(), 4000UL);
        }
    }
}

void send_telemetry() {
    message_sequence++;
    StaticJsonDocument<1024> doc;
    doc["schema_version"] = "1.0.0";
    doc["message_id"] = "MSG_" + String(millis()) + "_" + String(random(1000, 9999));
    doc["asset_id"] = ASSET_ID;
    doc["sequence"] = message_sequence;
    doc["source_time"] = get_current_epoch();
    JsonObject metrics = doc.createNestedObject("metrics");
    // Không tạo số liệu điện giả khi chưa có đồng hồ đo công suất.
    metrics["power_w"] = 0.0;
    metrics["energy_wh"] = 0.0;
    metrics["voltage_v"] = 0.0;
    metrics["current_a"] = 0.0;
    metrics["power_factor"] = 0.0;
    metrics["temperature_c"] = latest_temperature_valid ? latest_temperature_c : 0.0f;
    metrics["ambient_lux"] = latest_ambient_valid ? latest_ambient_lux : 0.0f;
    metrics["temperature_valid"] = latest_temperature_valid;
    metrics["ambient_valid"] = latest_ambient_valid;
    metrics["electrical_measurements_available"] = false;
    doc["brightness_pct"] = current_brightness;
    doc["relay_state"] = is_powered;
    doc["quality"] = (latest_temperature_valid && latest_ambient_valid) ? "GOOD" : "DEGRADED";
    char buffer[1024];
    serializeJson(doc, buffer);
    mqttClient.publish(TOPIC_TELEMETRY, buffer);
}

void setup() {
    Serial.begin(115200);
    delay(500);
    pinMode(PIN_RELAY_POWER, OUTPUT);
    digitalWrite(PIN_RELAY_POWER, RELAY_INACTIVE_LEVEL); // Boot mặc định OFF.
    pinMode(PIN_STATUS_LED, OUTPUT);
    pinMode(PIN_LDR_LUX, INPUT);
    pinMode(PIN_TEMP_SENSOR, INPUT);
    analogReadResolution(12);

    if (!outputManager.begin()) {
        Serial.println("[FATAL] Selected output backend unavailable; keep relay OFF.");
        return;
    }
    output_backend_ready = true;
    outputManager.emergencyOff();
    set_relay(false);

    connect_wifi();
    mqttClient.setServer(MQTT_BROKER, MQTT_PORT);
    mqttClient.setCallback(handle_incoming_command);
    mqttClient.setBufferSize(1024);
    update_mqtt_disconnect_timer();
    Serial.printf("[BOOT] Output backend: %s; default state OFF\n", outputManager.activeBackendName());
}

void loop() {
    if (!output_backend_ready) {
        set_relay(false);
        delay(100);
        return;
    }
    if (!mqttClient.connected()) reconnect_mqtt();
    else mqttClient.loop();
    update_mqtt_disconnect_timer();

    const unsigned long now = millis();
    if (now - last_control_time >= 50UL) {
        last_control_time = now;
        apply_control_cycle();
        if (is_powered) {
            const float next_pct = pwmFade.tick(now);
            if (!outputManager.setFinalBrightness(next_pct)) {
                outputManager.emergencyOff();
                pwmFade.forceOff();
                current_brightness = 0;
                set_relay(false);
                Serial.println("[FATAL] Output backend write failed; relay opened.");
            } else {
                current_brightness = static_cast<uint8_t>(next_pct + 0.5f);
                if (next_pct <= 0.0f) set_relay(false);
            }
        }
    }
    if (now - last_telemetry_time >= TELEMETRY_INTERVAL_MS) {
        last_telemetry_time = now;
        send_telemetry();
    }
    delay(5);
}
