#ifndef LIGHTING_CONTROL_OUTPUT_PWM_FADE_CONTROLLER_H
#define LIGHTING_CONTROL_OUTPUT_PWM_FADE_CONTROLLER_H
#include <stdint.h>
namespace lighting {
class PwmFadeController {
public:
    PwmFadeController() : current_(0), start_(0), target_(0), start_ms_(0), duration_ms_(4000), active_(false) {}
    bool start(float target_pct, uint32_t now_ms, uint32_t duration_ms = 4000);
    float tick(uint32_t now_ms);
    bool active() const { return active_; }
    float currentPct() const { return current_; }
    float targetPct() const { return target_; }
    void hold() { start_ = current_; target_ = current_; active_ = false; }
    void forceOff() { current_ = 0; start_ = 0; target_ = 0; active_ = false; }
private:
    float current_, start_, target_;
    uint32_t start_ms_, duration_ms_;
    bool active_;
};
}  // namespace lighting
#endif
