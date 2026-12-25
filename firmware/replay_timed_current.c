#include "servosense_timed_current.h"
#include <stdio.h>
#include <stdint.h>
#include <inttypes.h>

int main(void) {
    uint32_t timestamp;
    int reset_request;
    int32_t readings[SS_ADC_READINGS_PER_SAMPLE];
    ss_classifier s;
    ss_config c=ss_default_config();
    if(!ss_init(&s,&c)) return 2;
    puts("time_ms,adc_mv,state,status,reset_request,reset_accepted");
    while(scanf("%" SCNu32 ",%d",&timestamp,&reset_request)==2) {
        for(size_t i=0; i<SS_ADC_READINGS_PER_SAMPLE; ++i)
            if(scanf(",%" SCNd32,&readings[i]) != 1) return 4;
        ss_sample_status st=ss_update_adc_batch_mv(&s,timestamp,readings,SS_ADC_READINGS_PER_SAMPLE);
        bool accepted=reset_request && ss_reset_fault(&s,timestamp);
        printf("%" PRIu32 ",%" PRIu32 ",%s,%s,%d,%d\n",timestamp,s.last_mean_mv,
            ss_state_name(s.state),ss_status_name(st),reset_request,accepted);
    }
    return ferror(stdin) ? 3 : 0;
}
