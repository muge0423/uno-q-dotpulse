#include <cassert>
#include <cstdio>
#include <set>
#include "../../dot_matrix_mcu.ino"
uint32_t clock_ms=0;
static std::string frame(){
  std::string s;
  for(int v : dpMatrix.actual){assert(v<=7);s+=char('0'+v);}
  assert(s==readFrame());return s;
}
int main(){
  setup();
  assert(Bridge.names.size()==4 && Bridge.names.count("dp_apply"));
  std::set<std::string> frames;
  for(int state=0;state<=4;state++){
    assert(applyState(state+1,state,0)==state+1);
    frames.insert(frame());
  }
  assert(frames.size()==5);
  assert(applyState(0,0,0)==-1 && applyState(6,5,0)==-1 && applyState(6,-1,0)==-1);
  assert(dpSeq==5 && readStatus().find("3,5,4,0,")==0);
  assert(applyState(6,THINKING,0)==6);
  auto start=frame();clock_ms+=181;loop();assert(start!=frame());
  clock_ms=dpLease+3000;readStatus();assert(!linkLost);
  ++clock_ms;assert(pingLink()==-1 && dpMode==FAULT && dpTrips==1);
  auto off=frame();assert(*std::max_element(off.begin(),off.end())=='1');
  clock_ms=0xfffffff0UL;assert(applyState(7,IDLE,0)==7 && !linkLost);
  clock_ms+=3001U;loop();assert(linkLost && dpTrips==2);
  assert(applyState(8,DONE,0)==8 && pingLink()==8);
  std::set<std::string> numbered;
  for(int id=1;id<=99;id++) for(int mode=1;mode<=4;mode++){
    assert(applyState(20+id,mode,id)==20+id);
    numbered.insert(frame());
  }
  assert(numbered.size()==396);
  assert(applyState(500,IDLE,1)==-1 && applyState(500,DONE,100)==-1);
  assert(applyState(500,DONE,-1)==-1 && dpNumber==99);
  clock_ms+=3001U;loop();assert(dpNumber==0 && linkLost);
  std::puts("PASS: 396 numbered displays, five states, invalid inputs, animation, watchdog, recovery, clock rollover.");
}
