#include "lighting_control/output/esp32_pwm_010v_output.h"
namespace lighting {
bool Esp32Pwm010VOutput::begin() {
    if (mapper_.maxDuty() == 0 || frequency_hz_ == 0) return false;
    // PlatformIO espressif32@6.10.0 sử dụng Arduino-ESP32 2.x LEDC API.
    if (ledcSetup(channel_, frequency_hz_, resolution_bits_) == 0) return false;
    ledcAttachPin(pin_, channel_);
    ready_ = true;
    return emergencyOff();
}
bool Esp32Pwm010VOutput::setBrightness(float brightness_pct) {
    if (!ready_) return false;
    uint32_t duty = 0;
    if (!mapper_.toDuty(brightness_pct, duty)) return false;
    ledcWrite(channel_, duty);
    return true;
}
bool Esp32Pwm010VOutput::emergencyOff() {
    if (!ready_) return false;
    ledcWrite(channel_, 0);
    return true;
}
}  // namespace lighting
