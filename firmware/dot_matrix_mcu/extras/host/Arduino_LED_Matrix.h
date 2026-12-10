#pragma once
#include <algorithm>
#include <cassert>
class Arduino_LED_Matrix { public:
 uint8_t actual[104]{}; int bits=0;
 void begin(){} void setGrayscaleBits(int n){bits=n;}
 void draw(const uint8_t *pixels){ assert(bits==3); std::copy_n(pixels,104,actual); }
};