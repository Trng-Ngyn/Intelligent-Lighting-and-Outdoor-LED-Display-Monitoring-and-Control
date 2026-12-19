#ifndef LIGHTING_CONTROL_OUTPUT_ESP32_PWM_010V_OUTPUT_H
#define LIGHTING_CONTROL_OUTPUT_ESP32_PWM_010V_OUTPUT_H
#include <Arduino.h>
#include "lighting_control/output/lighting_output.h"
#include "lighting_control/output/pwm_010v_mapper.h"
namespace lighting {
class Esp32Pwm010VOutput : public ILightingOutput {
public:
    Esp32Pwm010VOutput(uint8_t pin, uint8_t channel, uint32_t frequency_hz = 5000,
                       uint8_t resolution_bits = 12)
        : pin_(pin), channel_(channel), frequency_hz_(frequency_hz), resolution_bits_(resolution_bits),
          mapper_(resolution_bits), ready_(false) {}
    bool begin() override;
    bool setBrightness(float brightness_pct) override;
    bool emergencyOff() override;
    const char* name() const override { return "ESP32_PWM_TO_0_10V_CONVERTER"; }
private:
    uint8_t pin_, channel_;
    uint32_t frequency_hz_;
    uint8_t resolution_bits_;
    Pwm010VMapper mapper_;
    bool ready_;
};
}  // namespace lighting
#endif
