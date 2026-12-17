// DotPulse v3 -- UNO Q / STM32U585, ArduinoCore-zephyr.
// All handlers are provide_safe: sketch-context callbacks, not the RPC worker.
#include <Arduino.h>
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>
#include <stdio.h>
#include <string.h>

enum { IDLE, THINKING, DECISION, DONE, FAULT };
Arduino_LED_Matrix dpMatrix;
static uint8_t dpPixels[2][104] = {};
static uint8_t dpActiveBuf = 0, dpMode = IDLE;
static int dpSeq = 0, dpNumber = 0;
static uint32_t dpPhase = 0, dpLease = 0, dpLastDraw = 0, dpFrames = 0, dpTrips = 0;
static bool linkLost = false;

static void pixel(uint8_t *out, int x, int y, uint8_t level) {
  if (x >= 0 && x < 13 && y >= 0 && y < 8) out[y * 13 + x] = level;
}

// Columns 0..6: two 3x5 decimal digits. Column 7 separates the 5x5 icon.
static void numberedFrame(uint8_t *out, uint32_t elapsed) {
  static const uint8_t digits[10][5] = {
    {7,5,5,5,7},{2,6,2,2,7},{7,1,7,4,7},{7,1,7,1,7},{5,5,7,1,1},
    {7,4,7,1,7},{7,4,7,5,7},{7,1,2,2,2},{7,5,7,5,7},{7,5,7,1,7}
  };
  static const uint8_t symbols[5][5] = {
    {0,0,0,0,0}, {0,0,21,0,0}, {4,4,4,0,4}, {0,1,2,20,8}, {17,10,4,10,17}
  };
  for (int y=0; y<5; ++y) {
    for (int x=0; x<3; ++x) {
      if (digits[dpNumber/10][y] & (4>>x)) pixel(out,x,y+1,5);
      if (digits[dpNumber%10][y] & (4>>x)) pixel(out,x+4,y+1,5);
    }
    for (int x=0; x<5; ++x) {
      if (symbols[dpMode][y] & (16>>x)) {
        bool dim = dpMode==THINKING && x!=int((elapsed/220)%3)*2;
        pixel(out,x+8,y+1,dim?2:7);
      }
    }
  }
}
static void render(uint32_t now) {
  uint8_t next = dpActiveBuf ^ 1;
  uint8_t *out = dpPixels[next];
  memset(out, 0, 104);
  uint32_t t = now - dpPhase;
  if (dpNumber) numberedFrame(out,t);
  else switch (dpMode) {
    case IDLE: {
      bool shut = t % 3800 >= 3580;
      for (int x : {3,4,8,9}) {
        pixel(out,x,3,5);
        if (!shut) pixel(out,x,2,7);
      }
      pixel(out,5,5,2);pixel(out,6,6,3);pixel(out,7,5,2);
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
    case DECISION: {
      for(int y=1;y<=4;y++) {
        pixel(out,6,y,7); pixel(out,5,y,3); pixel(out,7,y,3);
      }
      pixel(out,6,6,7);
      break;
    }
    case FAULT: {
      for(int y=1;y<=7;y++) {
        pixel(out,2+y,y,linkLost?1:7);
        pixel(out,10-y,y,linkLost?1:7);
      }
      break;
    }
    case DONE: {
      const uint8_t ys[]={4,5,6,5,4,3,2,1};
      for(int k=0;k<8;k++){pixel(out,2+k,ys[k],7);pixel(out,2+k,ys[k]+1,3);}
      break;
    }
  }
  dpMatrix.draw(out);
  dpActiveBuf=next;
  dpFrames++; dpLastDraw=now;
}
static void expireLease(uint32_t now) {
  if (!linkLost && (uint32_t)(now-dpLease)>3000U) {
    linkLost=true; dpNumber=0; dpMode=FAULT; dpPhase=now; dpTrips++; render(now);
  }
}
static int applyState(int seq,int state,int number) {
  if (seq<1 || state<IDLE || state>FAULT || number<0 || number>99 || (state==IDLE && number)) return -1;
  uint32_t now=millis();
  expireLease(now);
  if (state!=dpMode || dpNumber!=number || linkLost) dpPhase=now;
  linkLost=false;
  dpMode=state; dpNumber=number;
  render(now);
  dpLease=now; dpSeq=seq; return seq;
}
static int pingLink() {
  uint32_t now=millis(); expireLease(now); dpLease=now; return linkLost ? -1 : dpSeq;
}
static String readStatus() {
  expireLease(millis());
  char buf[75];
  snprintf(buf,sizeof(buf),"3,%d,%d,%d,%lu,%lu",dpSeq,(int)dpMode,dpNumber,(unsigned long)dpFrames,(unsigned long)dpTrips);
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
  if((dpMode==IDLE || dpMode==THINKING)
      && (uint32_t)(now-dpLastDraw)>=60) render(now);
  delay(1);
}
