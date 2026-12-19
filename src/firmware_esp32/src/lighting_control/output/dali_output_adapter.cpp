#include "lighting_control/output/dali_output_adapter.h"
namespace lighting {
bool DaliControllerOutput::begin() {
    ModuleResult result = controller_.setBrightness(device_, 0.0f);
    ready_ = result.status != ModuleStatus::ERROR;
    return ready_;
}
bool DaliControllerOutput::setBrightness(float brightness_pct) {
    if (!ready_) return false;
    ModuleResult result = controller_.setBrightness(device_, brightness_pct);
    return result.status != ModuleStatus::ERROR;
}
bool DaliControllerOutput::emergencyOff() {
    if (!ready_) return false;
    ModuleResult result = controller_.setBrightness(device_, 0.0f);
    return result.status != ModuleStatus::ERROR;
}
}  // namespace lighting
