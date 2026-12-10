// DotPulse v1 -- UNO Q / STM32U585, ArduinoCore-zephyr.
// All handlers are provide_safe: sketch-context callbacks, not the RPC worker.
#include <Arduino.h>
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>
#include <stdio.h>
#include <string.h>

enum { IDLE, THINKING, PROGRESS, DECISION, FOCUS, DONE, CUSTOM, OFFLINE };
Arduino_LED_Matrix dpMatrix;
static uint8_t dpPixels[2][104] = {}, dpCustom[104] = {};
static uint8_t dpActiveBuf = 0, dpMode = OFFLINE;
static int dpValue = 0, dpSeq = 0;
static uint32_t dpPhase = 0, dpLease = 0, dpLastDraw = 0, dpFrames = 0, dpTrips = 0;
static char dpLabel[25] = {0};

static void pixel(uint8_t *out, int x, int y, uint8_t level) {
  if (x >= 0 && x < 13 && y >= 0 && y < 8) out[y * 13 + x] = level;
}

// 3x5 bitmaps, from top row to bottom row, b2 = left column.
static const uint8_t letters[][5] = {
  {2,5,7,5,5},{6,5,6,5,6},{3,4,4,4,3},{6,5,5,5,6},
  {7,4,6,4,7},{7,4,6,4,4},{3,4,5,5,3},{5,5,7,5,5},
  {7,2,2,2,7},{1,1,1,5,2},{5,5,6,5,5},{4,4,4,4,7},
  {5,7,7,5,5},{5,7,7,7,5},{2,5,5,5,2},{6,5,6,4,4},
  {2,5,5,7,3},{6,5,6,5,5},{3,4,2,1,6},{7,2,2,2,2},
  {5,5,5,5,7},{5,5,5,5,2},{5,5,7,7,5},{5,5,2,5,5},
  {5,5,2,2,2},{7,1,2,4,7},
  {7,5,5,5,7},{2,6,2,2,7},{6,1,2,4,7},{6,1,2,1,6},
  {5,5,7,1,1},{7,4,6,1,6},{3,4,7,5,7},{7,1,2,2,2},
  {7,5,7,5,7},{7,5,7,1,6},
  {2,2,2,0,2},{6,1,2,0,2},{0,0,7,0,0},{0,0,0,0,2},{0,2,0,2,0},{0,0,0,0,0}
};
static uint8_t glyph(char c) {
  if (c >= 'a' && c <= 'z') c -= 32;
  if (c >= 'A' && c <= 'Z') return c - 'A';
  if (c >= '0' && c <= '9') return 26 + c - '0';
  return c=='!' ? 36 : c=='-' ? 38 : c=='.' ? 39 : c==':' ? 40 : c==' ' ? 41 : 37;
}
static void render(uint32_t now) {
  uint8_t next = dpActiveBuf ^ 1;
  uint8_t *out = dpPixels[next];
  memset(out, 0, 104);
  uint32_t t = now - dpPhase;
  switch (dpMode) {
    case IDLE: case OFFLINE: {
      bool dim = dpMode == OFFLINE;
      bool shut = t % 3800 >= 3580;
      for (int x : {3,4,8,9}) {
        pixel(out,x,3,dim?1:5);
        if (!shut) pixel(out,x,2,dim?1:7);
      }
      if (!dim) {pixel(out,5,5,2);pixel(out,6,6,3);pixel(out,7,5,2);}
      break;
    }
    case THINKING: {
      for(int i=0;i<3;i++) {
        int x=2+4*i, age=int((t/180+3-i)%3);
        int y=4-(age==0), light=age==0?7:age==1?4:2;
        pixel(out,x,y,light);pixel(out,x+1,y,light);
      }
      break;
    }
    case PROGRESS: {
      for(int x=0;x<13;x++) {pixel(out,x,2,2);pixel(out,x,5,2);}
      for(int y=3;y<=4;y++) {
        pixel(out,0,y,2); pixel(out,12,y,2);
        for(int x=0;x<11;x++) {
          int n=dpValue*11-x*100;
          if(n>0) pixel(out,1+x,y,n>=100?7:(n*6/100+1));
        }
      }
      break;
    }
    case DECISION: {
      for(int y=1;y<=4;y++) pixel(out,1,y,7);
      pixel(out,1,6,7);
      const char *s=dpLabel[0]?dpLabel:"WAIT";
      int n=strlen(s), span=4*n+10;
      int left=4-int((t/130)%span);
      for(int i=0;i<n;i++) {
        int origin=left+4*i;
        if(origin>12 || origin+2<4) continue;
        const uint8_t *g=letters[glyph(s[i])];
        for(int y=0;y<5;y++) for(int x=0;x<3;x++)
          if(origin+x>=4 && (g[y] & (4>>x))) pixel(out,origin+x,1+y,5);
      }
      break;
    }
    case FOCUS: {
      for(int x=2;x<=8;x++) {pixel(out,x,0,4);pixel(out,x,7,4);}
      for(int y=1;y<=6;y++){int inset=(y==1||y==6)?0:(y==2||y==5)?1:2;
        pixel(out,2+inset,y,3);pixel(out,8-inset,y,3);}
      int top=(dpValue*3+99)/100, bottom=((100-dpValue)*3+99)/100;
      for(int j=0;j<top;j++) for(int x=5-j;x<=5+j;x++) pixel(out,x,3-j,6);
      for(int j=0;j<bottom;j++) for(int x=3+j;x<=7-j;x++) pixel(out,x,6-j,6);
      for(int y=0;y<8;y++) if(dpValue*8>y*100) pixel(out,11,7-y,5);
      break;
    }
    case DONE: {
      const uint8_t ys[]={4,5,6,5,4,3,2,1};
      for(int k=0;k<8;k++){pixel(out,2+k,ys[k],7);pixel(out,2+k,ys[k]+1,3);}
      break;
    }
    case CUSTOM: memcpy(out,dpCustom,104); break;
  }
  dpMatrix.draw(out);
  dpActiveBuf=next;
  dpFrames++; dpLastDraw=now;
}
static void expireLease(uint32_t now) {
  if (dpMode!=OFFLINE && (uint32_t)(now-dpLease)>3000U) {
    dpMode=OFFLINE; dpPhase=now; dpTrips++; render(now);
  }
}
static int applyState(int seq,int state,int value,String label,String frame) {
  if (seq<1 || state<IDLE || state>OFFLINE || label.length()>24) return -1;
  if ((state==PROGRESS || state==FOCUS) ? (value<0 || value>100) : (value!=0)) return -1;
  if (frame.length()!=(state==CUSTOM ? 104U : 0U)) return -1;
  for(unsigned i=0;i<label.length();i++) if((uint8_t)label[i]<32 || (uint8_t)label[i]>126) return -1;
  for(unsigned i=0;i<frame.length();i++) if(frame[i]<'0' || frame[i]>'7') return -1;
  uint32_t now=millis();
  expireLease(now);
  if (state!=dpMode || (state==DECISION && strcmp(label.c_str(),dpLabel))) dpPhase=now;
  dpMode=state; dpValue=value; memcpy(dpLabel,label.c_str(),label.length()+1);
  if(state==CUSTOM) for(int i=0;i<104;i++) dpCustom[i]=frame[i]-'0';
  render(now); // synchronous driver submission, not an optical measurement
  dpLease=now; dpSeq=seq; return seq;
}
static int pingLink() {
  uint32_t now=millis(); expireLease(now); dpLease=now; return dpSeq;
}
static String readStatus() {
  expireLease(millis());
  char buf[75];
  snprintf(buf,sizeof(buf),"1,%d,%d,%lu,%lu",dpSeq,(int)dpMode,(unsigned long)dpFrames,(unsigned long)dpTrips);
  return String(buf);
}
// Diagnostic-only readback: the exact logical buffer handed to the driver.
static String readFrame() {
  expireLease(millis()); char buf[105];
  for(int i=0;i<104;i++) buf[i]='0'+dpPixels[dpActiveBuf][i];
  buf[104]=0; return String(buf);
}

void setup() {
  dpMatrix.begin();
  dpMatrix.setGrayscaleBits(3);
  dpPhase=millis(); render(dpPhase);
  Bridge.begin();
  Bridge.provide_safe("dp_apply",applyState);
  Bridge.provide_safe("dp_ping",pingLink);
  Bridge.provide_safe("dp_status",readStatus);
  Bridge.provide_safe("dp_frame",readFrame);
}
void loop() {
  uint32_t now=millis();
  expireLease(now);
  if((dpMode==IDLE || dpMode==OFFLINE || dpMode==THINKING || dpMode==DECISION)
      && (uint32_t)(now-dpLastDraw)>=60) render(now);
  delay(1);
}
