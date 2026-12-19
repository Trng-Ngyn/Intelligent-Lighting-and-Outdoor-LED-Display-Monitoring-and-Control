#include "lighting_control/ntc_thermistor.h"
#include <math.h>
namespace lighting {
bool NtcThermistor::adcToCelsius(uint16_t raw, const NtcConfig& c, float& out) {
    if (c.adc_max == 0 || raw == 0 || raw >= c.adc_max || c.v_ref <= 0 ||
        c.fixed_resistor_ohm <= 0 || c.ntc_r25_ohm <= 0 || c.beta_kelvin <= 0 || c.t25_kelvin <= 0) return false;
    const float ratio = static_cast<float>(raw) / static_cast<float>(c.adc_max);
    const float resistance = c.ntc_to_ground
        ? c.fixed_resistor_ohm * ratio / (1.0f - ratio)
        : c.fixed_resistor_ohm * (1.0f - ratio) / ratio;
    const float inv_t = (1.0f / c.t25_kelvin) + logf(resistance / c.ntc_r25_ohm) / c.beta_kelvin;
    if (inv_t <= 0 || isnan(inv_t)) return false;
    out = (1.0f / inv_t) - 273.15f;
    return !isnan(out) && out >= -40.0f && out <= 150.0f;
}
}  // namespace lighting
