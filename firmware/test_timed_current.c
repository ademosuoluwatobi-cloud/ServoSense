#include "servosense_timed_current.h"
#include <assert.h>
#include <stdio.h>
#include <stdint.h>

#define N SS_NORMAL
#define A SS_ADVISORY
#define F SS_FAULT

static ss_classifier fresh(void) {
    ss_classifier s;
    ss_config c = ss_default_config();
    assert(ss_init(&s,&c));
    return s;
}
static ss_sample_status update_constant(ss_classifier *s, uint32_t t, int32_t mv) {
    int32_t samples[SS_ADC_READINGS_PER_SAMPLE];
    for (size_t i = 0; i < SS_ADC_READINGS_PER_SAMPLE; ++i) samples[i] = mv;
    return ss_update_adc_batch_mv(s,t,samples,SS_ADC_READINGS_PER_SAMPLE);
}
typedef struct { size_t calls; bool fail; } callback_fixture;
static bool adc_callback(void *ctx, int32_t *out) {
    callback_fixture *f=ctx;
    size_t i=f->calls++;
    *out = i%2 ? 2500 : 2400;
    return !(f->fail && i%16 == 3);
}
static void at(ss_classifier *s, uint32_t t, int32_t mv, ss_current_state expected) {
    assert(update_constant(s,t,mv)==SS_SAMPLE_OK);
    if(s->state!=expected) {
        fprintf(stderr,"At %lu ms, measured %ld mV: expected %s, got %s\n",
                (unsigned long)t,(long)mv,ss_state_name(expected),ss_state_name(s->state));
        assert(0);
    }
}
static void span(ss_classifier *s,uint32_t start,uint32_t end,int32_t mv,ss_current_state expected) {
    uint32_t t;
    for(t=start;t<=end;t++) at(s,t,mv,expected);
}
/* Thresholds are 2420/880 mV (+/-11A), 2140/1160 (+/-7A),
 * 2525/775 (+/-12.5A), and 2105/1195 (+/-6.5A).
 * Any value exactly equal to a threshold does NOT qualify. */
int main(void) {
    ss_classifier s;
    ss_config c;
    uint32_t i;

    s=fresh();
    span(&s,0,2,2630,N);        /* +14A: 3 observed samples, no 5ms fault. */
    span(&s,3,600,2000,N);
    puts("PASS 1 short severe spike rejected");

    s=fresh();
    span(&s,0,18,2455,N);
    span(&s,19,600,2000,N);
    puts("PASS 2 19ms moderate spike rejected");

    s=fresh();
    span(&s,0,19,2455,N);
    at(&s,20,2455,A);
    span(&s,21,100,2119,A);     /* 6.7A cannot recover. */
    span(&s,101,600,2070,A);    /* 499ms elapsed since first recovery sample. */
    at(&s,601,2070,N);
    puts("PASS 3 20ms fast advisory; 500ms recovery");

    s=fresh();
    span(&s,0,1999,2210,N);     /* +8A */
    at(&s,2000,2210,A);
    puts("PASS 4 sustained >7A advisory at 2000ms");

    s=fresh();
    span(&s,0,4,705,N);         /* -13.5A */
    at(&s,5,705,F);
    span(&s,6,100,1090,F);      /* -8A, remain fault; never downgrade. */
    span(&s,101,349,1230,F);    /* -6A, recovery attempt interrupted. */
    at(&s,350,1195,F);          /* exactly -6.5A, does not recover. */
    span(&s,351,850,1230,F);
    at(&s,851,1230,F);
    assert(ss_reset_fault(&s,851));
    assert(s.state==N);
    puts("PASS 5 reverse fault remains latched beyond 500ms; explicit safe reset");

    s=fresh();
    span(&s,0,19,845,N);
    at(&s,20,845,A);
    span(&s,21,25,740,A);
    at(&s,26,740,F);
    puts("PASS 6 reverse fast advisory then fault priority");

    s=fresh();
    span(&s,0,19,2420,N);       /* exactly +11A */
    span(&s,20,2000,2140,N);    /* exactly +7A */
    span(&s,2001,2006,2525,N);  /* exactly +12.5A */
    puts("PASS 7 strict equal-threshold boundaries");

    s=fresh();
    span(&s,0,1000,2210,N);
    at(&s,1001,2140,N);         /* Break sustained-timer run. */
    span(&s,1002,3001,2210,N);
    at(&s,3002,2210,A);
    puts("PASS 8 contiguous sustained threshold required");

    s=fresh();
    at(&s,UINT32_MAX-2u,2630,N);
    at(&s,UINT32_MAX-1u,2630,N);
    at(&s,UINT32_MAX,2630,N);
    at(&s,0u,2630,N);
    at(&s,1u,2630,N);
    at(&s,2u,2630,F);
    assert(update_constant(&s,2u,0)==SS_SAMPLE_DUPLICATE);
    assert(update_constant(&s,1u,0)==SS_SAMPLE_STALE);
    assert(s.state==F);
    puts("PASS 9 rollover, duplicate and stale timestamps");

    s=fresh();
    at(&s,0,2630,N);
    at(&s,1,2630,N);
    assert(update_constant(&s,10,2630)==SS_SAMPLE_GAP);
    assert(s.state==N);
    span(&s,11,14,2630,N);
    at(&s,15,2630,F);
    assert(update_constant(&s,16,3301)==SS_SAMPLE_BAD_ADC);
    assert(s.state==F);
    span(&s,17,200,2000,F);
    assert(update_constant(&s,800,2000)==SS_SAMPLE_GAP);
    assert(s.state==F);
    span(&s,801,1299,2000,F);
    at(&s,1300,2000,F);
    assert(ss_reset_fault(&s,1300) && s.state==N);
    puts("PASS 10 invalid/missing samples reset intervals; preserve prior state");

    c=ss_default_config();
    c.advisory_fast_ms=10;
    c.advisory_sustained_ms=100;
    c.fault_ms=4;
    c.recovery_ms=50;
    c.zero_mv=1700;
    assert(ss_init(&s,&c));
    span(&s,0,9,2505,N);
    at(&s,10,2505,A);
    span(&s,11,14,780,A);
    at(&s,15,780,F);
    span(&s,16,65,2050,F);
    at(&s,66,2050,F);
    assert(ss_reset_fault(&s,66) && s.state==N);
    puts("PASS 11 configurable times and calibrated zero");

    c=ss_default_config();
    c.recovery_ma=8000;
    assert(!ss_init(&s,&c));
    assert(update_constant(&s,0,1650)==SS_SAMPLE_NOT_READY);
    c=ss_default_config();
    c.fault_ms=1; /* 2ms gap setting incompatible. */
    assert(!ss_config_valid(&c));
    c=ss_default_config();
    c.zero_mv=800;
    assert(!ss_config_valid(&c));
    puts("PASS 12 invalid configurations rejected");

    s=fresh();
    span(&s,0,4,2630,N);
    at(&s,5,2630,F);
    for(i=6;i<10000;i++) at(&s,i,2630,F);
    assert(s.fault.elapsed_ms==s.config.fault_ms);
    puts("PASS 13 elapsed counter saturates during long fault");
    s=fresh();
    span(&s,0,4,2630,N); at(&s,5,2630,F);
    assert(!ss_reset_fault(&s,5));
    at(&s,6,2106,F); assert(!ss_reset_fault(&s,6));  /* +6.514 A */
    at(&s,7,1194,F); assert(!ss_reset_fault(&s,7));  /* -6.514 A */
    at(&s,8,1195,F); assert(ss_reset_fault(&s,8) && s.state==N);
    puts("PASS 14 reset refused above +/-6.5 A; accepted exactly -6.5 A");

    s=fresh();
    span(&s,0,4,2630,N); at(&s,5,2630,F);
    assert(!ss_reset_fault(&s,6));   /* no fresh sample */
    assert(update_constant(&s,6,3301)==SS_SAMPLE_BAD_ADC);
    assert(!ss_reset_fault(&s,6));
    assert(update_constant(&s,10,1650)==SS_SAMPLE_GAP);
    assert(!ss_reset_fault(&s,10));
    at(&s,11,1650,F);
    assert(!ss_reset_fault(&s,12));
    assert(update_constant(&s,11,1650)==SS_SAMPLE_DUPLICATE);
    assert(!ss_reset_fault(&s,11));
    at(&s,12,1650,F);
    assert(update_constant(&s,10,1650)==SS_SAMPLE_STALE);
    assert(!ss_reset_fault(&s,12));
    at(&s,13,1650,F); assert(ss_reset_fault(&s,13));
    puts("PASS 15 reset refuses stale, invalid, duplicate, missing and gap data");

    s=fresh();
    { int32_t batch[16]; 
      for(size_t j=0;j<16;j++) batch[j]=1650;
      batch[0]=3300;
      for(uint32_t t=0;t<=25;t++) assert(ss_update_adc_batch_mv(&s,t,batch,16)==SS_SAMPLE_OK && s.state==N);
      assert(s.last_mean_mv==1753);
      batch[1]=-1;
      assert(ss_update_adc_batch_mv(&s,26,batch,16)==SS_SAMPLE_BAD_ADC);
      batch[1]=1650;
      assert(ss_update_adc_batch_mv(&s,27,batch,15)==SS_SAMPLE_BAD_ADC);
      assert(ss_update_adc_batch_mv(&s,28,NULL,16)==SS_SAMPLE_BAD_ADC);
    }
    puts("PASS 16 16-reading average rejects isolated sample and invalid or short batches");

    s=fresh();
    { callback_fixture fx={0,false};
      for(uint32_t t=0;t<=20;t++) assert(ss_capture_adc_mv(&s,t,adc_callback,&fx)==SS_SAMPLE_OK);
      assert(fx.calls==21*16 && s.last_mean_mv==2450 && s.state==A);
      fx.fail=true;
      assert(ss_capture_adc_mv(&s,21,adc_callback,&fx)==SS_SAMPLE_BAD_ADC);
      assert(fx.calls==22*16 && s.state==A);
    }
    puts("PASS 17 callback acquires all 16 readings each 1 ms call");

    s=fresh();
    { int32_t batch[16];
      for(size_t j=0;j<16;j++) batch[j]=2525;
      batch[0]=2526; /* mean 2525.0625 mV, display rounds to threshold */
      for(uint32_t t=0;t<5;t++) assert(ss_update_adc_batch_mv(&s,t,batch,16)==SS_SAMPLE_OK && s.state==N);
      assert(ss_update_adc_batch_mv(&s,5,batch,16)==SS_SAMPLE_OK && s.state==F);
      assert(s.last_mean_mv==2525);
      for(size_t j=0;j<16;j++) batch[j]=2105;
      batch[0]=2106;
      assert(ss_update_adc_batch_mv(&s,6,batch,16)==SS_SAMPLE_OK);
      assert(s.last_mean_mv==2105 && !ss_reset_fault(&s,6));
      batch[0]=2105;
      assert(ss_update_adc_batch_mv(&s,7,batch,16)==SS_SAMPLE_OK);
      assert(ss_reset_fault(&s,7) && s.state==N);
    }
    puts("PASS 18 exact fraction comparisons avoid rounding near thresholds");
    puts("ALL 18 HOST TEST CASES PASSED (no MCU/hardware validation)");
    return 0;
}
