#ifndef ID6_B57_OIL_H
#define ID6_B57_OIL_H

#include "diag_link.h"
#include "gauge_core.h"

/* Experimental until compared with independent oil readings. A test build
 * can enable this for both collectors without changing either launcher. */
#ifndef ID6_B57_OIL
#define ID6_B57_OIL 0
#endif

enum b57_oil_state { OIL_OBD, OIL_IDENTIFY, OIL_4517, OIL_OBD_ONLY };

/* One request per scheduled oil sample. State belongs to the worker, not
 * the socket (WarmDeck releases its HSFZ lease after each cycle). */
static inline int b57_read_oil(struct diag_link *link, enum b57_oil_state *state,
                               unsigned timeout, double *value, unsigned *negative) {
    static const unsigned char pid[]={1,0x5c}, pid_ok[]={0x41,0x5c};
    static const unsigned char id[]={0x22,0xf1,0x50}, id_ok[]={0x62,0xf1,0x50};
    static const unsigned char oil[]={0x22,0x45,0x17}, oil_ok[]={0x62,0x45,0x17};
    unsigned char reply[16];
    int n;
    if (*state==OIL_IDENTIFY) {
        n=diag_link_request(link,0x12,id,3,id_ok,3,reply,sizeof reply,timeout,negative);
        *state=n==6 && reply[3]==0x0f && reply[4]==0x1f && reply[5]==0xe8 ?
               OIL_4517 : OIL_OBD_ONLY;
        if (n==-1) *state=OIL_OBD;
        return n==-1 || n==-3 ? n : 0;
    }
    if (*state==OIL_4517) {
        n=diag_link_request(link,0x12,oil,3,oil_ok,3,reply,sizeof reply,timeout,negative);
        if (n==-1) *state=OIL_OBD;
        if (n<0) return n==-2 ? 0 : n;
        return n==5 && bd_decode_scaled(2,0,reply+3,2,1,100,-100,-48,170,value);
    }
    n=diag_link_request(link,0x12,pid,2,pid_ok,2,reply,sizeof reply,timeout,negative);
    if (*state==OIL_OBD && n==-2 && *negative==0x12) {
        *state=OIL_IDENTIFY;
        *negative=0; /* Use the normal oil period instead of the unsupported-PID delay. */
    }
    if (n<0) return n==-2 ? 0 : n;
    return n==3 && bd_decode_obd(0x5c,reply+2,1,value);
}
#endif
