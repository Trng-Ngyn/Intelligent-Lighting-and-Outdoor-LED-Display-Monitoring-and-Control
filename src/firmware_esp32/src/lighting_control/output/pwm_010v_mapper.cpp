#include "lighting_control/output/pwm_010v_mapper.h"
#include <math.h>
namespace lighting {
uint32_t Pwm010VMapper::maxDuty() const {
    if (resolution_bits_ < 1 || resolution_bits_ > 16) return 0;
    return (1UL << resolution_bits_) - 1UL;
}
bool Pwm010VMapper::toDuty(float brightness_pct, uint32_t& duty) const {
    if (isnan(brightness_pct) || brightness_pct < 0.0f || brightness_pct > 100.0f || maxDuty() == 0) return false;
    duty = static_cast<uint32_t>(floorf((brightness_pct / 100.0f) * maxDuty() + 0.5f));
    return true;
}
float Pwm010VMapper::expectedVoltage(float brightness_pct) {
    if (isnan(brightness_pct) || brightness_pct < 0.0f || brightness_pct > 100.0f) return NAN;
    return brightness_pct / 10.0f;
}
}  // namespace lighting
