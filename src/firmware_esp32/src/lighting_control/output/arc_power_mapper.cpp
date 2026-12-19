#include "lighting_control/output/arc_power_mapper.h"
#include <math.h>
namespace lighting {
bool DaliLogarithmicArcPowerMapper::map(float brightness_pct,
                                        const DaliDevice& device,
                                        uint8_t& arc_level) const {
    if (isnan(brightness_pct) || brightness_pct < 0.0f || brightness_pct > 100.0f ||
        device.min_level < 1 || device.min_level > 254 ||
        device.max_level < device.min_level || device.max_level > 254) return false;
    if (brightness_pct == 0.0f) { arc_level = 0; return true; }
    const float bounded = brightness_pct < 0.1f ? 0.1f : brightness_pct;
    const float raw = 1.0f + (253.0f / 3.0f) * (log10f(bounded) + 1.0f);
    int level = static_cast<int>(floorf(raw + 0.5f));
    if (level < device.min_level) level = device.min_level;
    if (level > device.max_level) level = device.max_level;
    arc_level = static_cast<uint8_t>(level);
    return true;
}
float DaliLogarithmicArcPowerMapper::nominalOutputPct(uint8_t arc_level) {
    if (arc_level == 0) return 0.0f;
    if (arc_level == 255) return NAN; // MASK không phải mức sáng.
    return powf(10.0f, ((static_cast<float>(arc_level) - 1.0f) / (253.0f / 3.0f)) - 1.0f);
}
}  // namespace lighting
