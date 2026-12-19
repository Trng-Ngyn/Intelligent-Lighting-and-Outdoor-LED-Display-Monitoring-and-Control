#ifndef LIGHTING_CONTROL_OUTPUT_DALI_OUTPUT_ADAPTER_H
#define LIGHTING_CONTROL_OUTPUT_DALI_OUTPUT_ADAPTER_H
#include "lighting_control/dali_controller.h"
#include "lighting_control/output/lighting_output.h"
namespace lighting {
// Adapter nối DaliDimmingController vào interface output dùng chung.
// IDaliBus cụ thể phải được triển khai theo model DALI Master/Opto-Isolated của Lab.
class DaliControllerOutput : public ILightingOutput {
public:
    DaliControllerOutput(DaliDimmingController& controller, const DaliDevice& device)
        : controller_(controller), device_(device), ready_(false) {}
    bool begin() override;
    bool setBrightness(float brightness_pct) override;
    bool emergencyOff() override;
    const char* name() const override { return "DALI_DT6_CONTROL_GEAR"; }
private:
    DaliDimmingController& controller_;
    const DaliDevice& device_;
    bool ready_;
};
}  // namespace lighting
#endif
