#ifndef LIGHTING_CONTROL_OUTPUT_ARC_POWER_MAPPER_H
#define LIGHTING_CONTROL_OUTPUT_ARC_POWER_MAPPER_H
#include "lighting_control/dali_controller.h"
namespace lighting {
class DaliLogarithmicArcPowerMapper : public IArcPowerMapper {
public:
    bool map(float brightness_pct, const DaliDevice& device,
             uint8_t& arc_level) const override;
    static float nominalOutputPct(uint8_t arc_level);
};
}  // namespace lighting
#endif
