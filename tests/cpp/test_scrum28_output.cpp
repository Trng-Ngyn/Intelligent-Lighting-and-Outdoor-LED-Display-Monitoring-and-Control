#include <cassert>
#include <cmath>
#include <iostream>
#include "lighting_control/output/arc_power_mapper.h"
#include "lighting_control/output/pwm_010v_mapper.h"
#include "lighting_control/output/lighting_output.h"
#include "lighting_control/output/pwm_fade_controller.h"
#include "lighting_control/ntc_thermistor.h"
#include "lighting_control/output/dali_bus_adapter.h"
#include "lighting_control/output/dali_output_adapter.h"
#include "lighting_control/output/esp32_pwm_010v_output.h"

using namespace lighting;
class FakeDaliMaster : public IDaliMasterModule {
public:
    bool available = true; int arc_calls = 0; int fade_calls = 0; uint8_t last_arc = 0;
    bool begin() override { return available; }
    bool transmitDirectArcPower(const DaliAddress&, uint8_t level) override { ++arc_calls; last_arc=level; return available; }
    bool configureFadeTime(const DaliAddress&, uint8_t) override { ++fade_calls; return available; }
};
class FakeOutput : public ILightingOutput {
public:
    bool ready = true; float last = 0; int calls = 0;
    bool begin() override { return ready; }
    bool setBrightness(float pct) override { if (!ready) return false; last=pct; ++calls; return true; }
    bool emergencyOff() override { return setBrightness(0); }
    const char* name() const override { return "FAKE"; }
};
int main() {
    DaliLogarithmicArcPowerMapper dali;
    DaliDevice device = {"driver-1", {DaliAddressType::BROADCAST, 0}, 1, 254};
    uint8_t arc = 0;
    assert(dali.map(0.0f, device, arc) && arc == 0);
    assert(dali.map(0.1f, device, arc) && arc == 1);
    assert(dali.map(1.0f, device, arc) && arc == 85);
    assert(dali.map(10.0f, device, arc) && arc == 170);
    assert(dali.map(50.0f, device, arc) && arc == 229);
    assert(dali.map(100.0f, device, arc) && arc == 254);
    assert(!dali.map(101.0f, device, arc));

    Pwm010VMapper pwm(12);
    uint32_t duty=0;
    assert(pwm.toDuty(0, duty) && duty == 0);
    assert(pwm.toDuty(50, duty) && duty == 2048);
    assert(pwm.toDuty(100, duty) && duty == 4095);
    assert(std::fabs(Pwm010VMapper::expectedVoltage(75)-7.5f)<0.001f);

    FakeOutput pwm_out, dali_out;
    LightingOutputManager manager(OutputMode::PWM_0_10V, &pwm_out, &dali_out);
    assert(manager.begin());
    assert(manager.setFinalBrightness(65));
    assert(pwm_out.last == 65 && dali_out.calls == 0);
    assert(manager.emergencyOff() && manager.lastCommandedPct() == 0);
    assert(!manager.setFinalBrightness(101));

    PwmFadeController fade;
    assert(fade.start(100, 1000, 4000));
    assert(std::fabs(fade.tick(3000)-50.0f)<0.001f);
    assert(fade.tick(5000)==100.0f && !fade.active());
    FakeDaliMaster physical_module;
    DaliBusAdapter dali_bus(physical_module);
    DaliAddress broadcast = {DaliAddressType::BROADCAST, 0};
    assert(!dali_bus.sendArcPower(broadcast, 100)); // Chưa begin.
    assert(dali_bus.begin());
    assert(dali_bus.sendArcPower(broadcast, 100));
    assert(!dali_bus.sendArcPower(broadcast, 255));
    assert(dali_bus.setFadeTime(broadcast, 6));
    assert(!dali_bus.setFadeTime(broadcast, 0));
    DaliLogarithmicArcPowerMapper dali_mapper;
    DaliDevice dali_device = {"driver-1", broadcast, 1, 254};
    DaliDimmingController dali_controller(dali_bus, dali_mapper);
    DaliControllerOutput dali_output(dali_controller, dali_device);
    assert(dali_output.begin());
    assert(dali_output.setBrightness(50));
    assert(dali_output.emergencyOff());
    const int pwm_calls_before_dali = pwm_out.calls;
    LightingOutputManager dali_manager(OutputMode::DALI, &pwm_out, &dali_output);
    assert(dali_manager.begin());
    assert(dali_manager.setFinalBrightness(20));
    assert(pwm_out.calls == pwm_calls_before_dali);

    NtcConfig ntc_cfg; float temp_c = 0;
    assert(NtcThermistor::adcToCelsius(2048, ntc_cfg, temp_c));
    assert(std::fabs(temp_c - 25.0f) < 0.2f);
    assert(!NtcThermistor::adcToCelsius(0, ntc_cfg, temp_c));

    std::cout << "SCRUM28_CPP_HOST_TESTS: PASS\n";
}
