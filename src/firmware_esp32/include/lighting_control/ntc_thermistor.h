#ifndef LIGHTING_CONTROL_NTC_THERMISTOR_H
#define LIGHTING_CONTROL_NTC_THERMISTOR_H
#include <stdint.h>
namespace lighting {
struct NtcConfig {
    uint16_t adc_max;
    float v_ref;
    float fixed_resistor_ohm;
    float ntc_r25_ohm;
    float beta_kelvin;
    float t25_kelvin;
    bool ntc_to_ground;
    NtcConfig() : adc_max(4095), v_ref(3.3f), fixed_resistor_ohm(10000.0f),
                  ntc_r25_ohm(10000.0f), beta_kelvin(3950.0f),
                  t25_kelvin(298.15f), ntc_to_ground(true) {}
};
class NtcThermistor {
public:
    static bool adcToCelsius(uint16_t raw_adc, const NtcConfig& config, float& temperature_c);
};
}  // namespace lighting
#endif
