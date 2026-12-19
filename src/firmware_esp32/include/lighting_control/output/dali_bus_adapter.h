#ifndef LIGHTING_CONTROL_OUTPUT_DALI_BUS_ADAPTER_H
#define LIGHTING_CONTROL_OUTPUT_DALI_BUS_ADAPTER_H
#include "lighting_control/dali_controller.h"
namespace lighting {
// Hợp đồng cấp thấp của module DALI Master/Opto-Isolated cụ thể.
// Driver này phải xử lý bus supply, cách ly, Manchester, timing và phản hồi.
class IDaliMasterModule {
public:
    virtual ~IDaliMasterModule() {}
    virtual bool begin() = 0;
    virtual bool transmitDirectArcPower(const DaliAddress& address, uint8_t arc_level) = 0;
    virtual bool configureFadeTime(const DaliAddress& address, uint8_t setting) = 0;
};

class DaliBusAdapter : public IDaliBus {
public:
    explicit DaliBusAdapter(IDaliMasterModule& module) : module_(module), ready_(false) {}
    bool begin() { ready_ = module_.begin(); return ready_; }
    bool sendArcPower(const DaliAddress& address, uint8_t arc_level) override;
    bool setFadeTime(const DaliAddress& address, uint8_t setting) override;
    bool ready() const { return ready_; }
private:
    IDaliMasterModule& module_;
    bool ready_;
};
}  // namespace lighting
#endif
