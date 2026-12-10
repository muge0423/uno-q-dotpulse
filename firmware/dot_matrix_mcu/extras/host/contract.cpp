#include <cassert>
#include <cstdio>
#include <set>
#include "../../dot_matrix_mcu.ino"
uint32_t clock_ms=0;
static std::string frame(){std::string s; for(int v : dpMatrix.actual){ assert(v<=7); s+=char('0'+v); } assert(s==readFrame()); return s;}
int main(){
 setup(); assert(dpSeq==0 && dpMode==OFFLINE && dpTrips==0 && dpFrames==1);
 assert(Bridge.names.size()==4 && Bridge.names.count("dp_apply"));
 assert(applyState(1,IDLE,0,"","")==1);
 std::string eyes=frame();
 for(int k=0;k<3;k++){clock_ms+=1000;pingLink();loop();}
 clock_ms+=600;loop();assert(frame()!=eyes); // blink not reset by ping
 assert(applyState(2,THINKING,0,"","")==2);
 std::string thought=frame();clock_ms+=181;loop();assert(thought!=frame());
 assert(applyState(3,PROGRESS,0,"","")==3);std::string p0=frame();
 assert(applyState(4,PROGRESS,50,"","")==4);std::string p50=frame();
 assert(applyState(5,PROGRESS,100,"","")==5);assert(frame()!=p50 && p0!=p50);
 assert(applyState(6,DECISION,0,"WAIT","")==6);std::string w=frame();clock_ms+=261;loop();assert(frame()!=w);auto phase=dpPhase;
 assert(applyState(7,DECISION,0,"WAIT","")==7 && dpPhase==phase);
 assert(applyState(8,FOCUS,94,"","")==8);std::string f=frame();
 assert(applyState(9,FOCUS,9,"","")==9 && f!=frame());
 assert(applyState(10,DONE,0,"","")==10);
 std::string a(104,'0'); for(int x=0;x<4;x++)a[x]='7';a[13]='7';a[26]='7';a[12]='3';a[91]=a[92]='5';a[103]='1';
 assert(applyState(11,CUSTOM,0,"",a)==11 && a==frame());
 uint32_t counter=dpFrames, lease=dpLease;
 assert(applyState(12,CUSTOM,0,"",std::string(104,'8'))==-1);
 assert(applyState(12,CUSTOM,0,"",std::string(103,'0'))==-1);
 assert(applyState(0,0,0,"","")==-1);
 assert(applyState(12,PROGRESS,101,"","")==-1 && applyState(12,FOCUS,-1,"","")==-1);
 assert(applyState(12,THINKING,0,"BAD\nLABEL","")==-1 && applyState(12,DONE,0,std::string(25,'a'),"")==-1);
 assert(dpFrames==counter && dpLease==lease && dpSeq==11 && frame()==a);
 clock_ms=lease+3000;readStatus();assert(dpMode==CUSTOM);
 clock_ms++; assert(pingLink()==11 && dpMode==OFFLINE && dpTrips==1);
 std::string off=frame(); assert(*std::max_element(off.begin(),off.end())<='1');
 assert(applyState(12,DONE,0,"","")==12 && dpMode==DONE);
 clock_ms=0xfffffff0UL; assert(applyState(13,PROGRESS,5,"","")==13);
 uint32_t beforeWrap=dpTrips; clock_ms+=3001U; loop(); assert(dpMode==OFFLINE && dpTrips==beforeWrap+1);
 assert(applyState(14,OFFLINE,0,"","")==14 && dpSeq==14);
 assert(readStatus().find("1,14,7,")==0);
 std::puts("PASS: 8 modes + animation/phase + frame round-trip + invalid-input atomicity + watchdog + clock rollover. Host mock, no hardware/optical evidence.");
}