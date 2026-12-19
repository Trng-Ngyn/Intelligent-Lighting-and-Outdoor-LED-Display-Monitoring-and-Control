#ifndef LIGHTING_CONTROL_OUTPUT_LIGHTING_OUTPUT_H
#define LIGHTING_CONTROL_OUTPUT_LIGHTING_OUTPUT_H
namespace lighting {
class ILightingOutput {
public:
    virtual ~ILightingOutput() {}
    virtual bool begin() = 0;
    virtual bool setBrightness(float brightness_pct) = 0;
    virtual bool emergencyOff() = 0;
    virtual const char* name() const = 0;
};
enum class OutputMode { PWM_0_10V, DALI };
class LightingOutputManager {
public:
    LightingOutputManager(OutputMode mode, ILightingOutput* pwm, ILightingOutput* dali)
        : mode_(mode), pwm_(pwm), dali_(dali), last_commanded_pct_(0.0f) {}
    bool begin();
    bool setFinalBrightness(float brightness_pct);
    bool emergencyOff();
    float lastCommandedPct() const { return last_commanded_pct_; }
    OutputMode mode() const { return mode_; }
    const char* activeBackendName() const;
private:
    ILightingOutput* active() const;
    OutputMode mode_;
    ILightingOutput* pwm_;
    ILightingOutput* dali_;
    float last_commanded_pct_;
};
}  // namespace lighting
#endif
