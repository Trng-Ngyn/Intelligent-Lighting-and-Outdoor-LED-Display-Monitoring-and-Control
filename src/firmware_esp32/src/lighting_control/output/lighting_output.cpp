#include "lighting_control/output/lighting_output.h"
namespace lighting {
ILightingOutput* LightingOutputManager::active() const {
    return mode_ == OutputMode::PWM_0_10V ? pwm_ : dali_;
}
bool LightingOutputManager::begin() {
    ILightingOutput* backend = active();
    return backend != 0 && backend->begin();
}
bool LightingOutputManager::setFinalBrightness(float brightness_pct) {
    if (brightness_pct < 0.0f || brightness_pct > 100.0f) return false;
    ILightingOutput* backend = active();
    if (backend == 0 || !backend->setBrightness(brightness_pct)) return false;
    last_commanded_pct_ = brightness_pct;
    return true;
}
bool LightingOutputManager::emergencyOff() {
    ILightingOutput* backend = active();
    if (backend == 0 || !backend->emergencyOff()) return false;
    last_commanded_pct_ = 0.0f;
    return true;
}
const char* LightingOutputManager::activeBackendName() const {
    ILightingOutput* backend = active();
    return backend ? backend->name() : "NO_BACKEND";
}
}  // namespace lighting
