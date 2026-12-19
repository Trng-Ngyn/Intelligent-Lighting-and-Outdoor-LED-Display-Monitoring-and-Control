#include "lighting_control/output/dali_bus_adapter.h"
namespace lighting {
bool DaliBusAdapter::sendArcPower(const DaliAddress& address, uint8_t arc_level) {
    if (!ready_ || arc_level == 255) return false; // 255 là MASK, không phải mức dimming.
    if (address.type == DaliAddressType::SHORT_ADDRESS && address.value > 63) return false;
    if (address.type == DaliAddressType::GROUP_ADDRESS && address.value > 15) return false;
    return module_.transmitDirectArcPower(address, arc_level);
}
bool DaliBusAdapter::setFadeTime(const DaliAddress& address, uint8_t setting) {
    if (!ready_ || setting < 1 || setting > 15) return false;
    if (address.type == DaliAddressType::SHORT_ADDRESS && address.value > 63) return false;
    if (address.type == DaliAddressType::GROUP_ADDRESS && address.value > 15) return false;
    return module_.configureFadeTime(address, setting);
}
}  // namespace lighting
