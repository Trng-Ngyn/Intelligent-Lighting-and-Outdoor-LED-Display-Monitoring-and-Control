#ifndef TEST_HOST_ARDUINO_H
#define TEST_HOST_ARDUINO_H
#include <cstdint>
inline uint32_t millis() { return 0; }
inline double ledcSetup(uint8_t, double frequency, uint8_t) { return frequency; }
inline void ledcAttachPin(uint8_t, uint8_t) {}
inline void ledcWrite(uint8_t, uint32_t) {}
#endif
