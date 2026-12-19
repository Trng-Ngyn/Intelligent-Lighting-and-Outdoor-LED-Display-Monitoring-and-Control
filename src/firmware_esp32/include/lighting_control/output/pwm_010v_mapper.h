#ifndef LIGHTING_CONTROL_OUTPUT_PWM_010V_MAPPER_H
#define LIGHTING_CONTROL_OUTPUT_PWM_010V_MAPPER_H
#include <stdint.h>
namespace lighting {
class Pwm010VMapper {
public:
    explicit Pwm010VMapper(uint8_t resolution_bits = 12)
        : resolution_bits_(resolution_bits) {}
    bool toDuty(float brightness_pct, uint32_t& duty) const;
    uint32_t maxDuty() const;
    static float expectedVoltage(float brightness_pct);
private:
    uint8_t resolution_bits_;
};
}  // namespace lighting
#endif
