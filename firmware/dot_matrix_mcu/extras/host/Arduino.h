#pragma once
#include <string>
#include <cstdint>
#include <initializer_list>
class String : public std::string {public: using std::string::string; String(const std::string&s):std::string(s){}};
extern uint32_t clock_ms;
inline uint32_t millis(){return clock_ms;}
inline void delay(unsigned ms){clock_ms+=ms;}