#include "lighting_control/output/pwm_fade_controller.h"
#include <math.h>
namespace lighting {
bool PwmFadeController::start(float target_pct, uint32_t now_ms, uint32_t duration_ms) {
    if (isnan(target_pct) || target_pct < 0.0f || target_pct > 100.0f || duration_ms == 0) return false;
    start_ = current_; target_ = target_pct; start_ms_ = now_ms; duration_ms_ = duration_ms;
    active_ = start_ != target_;
    if (!active_) current_ = target_;
    return true;
}
float PwmFadeController::tick(uint32_t now_ms) {
    if (!active_) return current_;
    const uint32_t elapsed = now_ms - start_ms_; // unsigned subtraction handles millis() wrap.
    float ratio = static_cast<float>(elapsed) / static_cast<float>(duration_ms_);
    if (ratio >= 1.0f) { current_ = target_; active_ = false; return current_; }
    if (ratio < 0.0f) ratio = 0.0f;
    current_ = start_ + (target_ - start_) * ratio;
    return current_;
}
}  // namespace lighting
