#pragma once
#include <set>
struct TestBridge {
 std::set<std::string> names;
 void begin(){}
 template<class F> void provide_safe(const char* name,F&&){names.insert(name);}
};
static TestBridge Bridge;