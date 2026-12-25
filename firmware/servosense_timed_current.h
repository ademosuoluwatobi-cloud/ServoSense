#ifndef SERVOSENSE_TIMED_CURRENT_H
#define SERVOSENSE_TIMED_CURRENT_H

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

/* Model calibration: INA240A1, gain 20 V/V, 3.5 milliohm shunt.
 * Nominal conversion = 70 mV/A. Configure measured zero at initialization.
 * The classifier emits a diagnostic state; it does not drive motor hardware. */
#define SS_MV_PER_AMP 70u
#define SS_ADC_READINGS_PER_SAMPLE 16u
#define SS_ADC_MAX_READINGS 1024u
#define SS_DEFAULT_ADVISORY_FAST_MA 11000u
#define SS_DEFAULT_ADVISORY_SUSTAINED_MA 7000u
#define SS_DEFAULT_FAULT_MA 12500u
#define SS_DEFAULT_RECOVERY_MA 6500u
#define SS_DEFAULT_ADVISORY_FAST_MS 20u
#define SS_DEFAULT_ADVISORY_SUSTAINED_MS 2000u
#define SS_DEFAULT_FAULT_MS 5u
#define SS_DEFAULT_RECOVERY_MS 500u
#define SS_DEFAULT_MAX_SAMPLE_GAP_MS 2u

typedef enum { SS_NORMAL=0, SS_ADVISORY=1, SS_FAULT=2 } ss_current_state;

typedef enum {
    SS_SAMPLE_OK=0,
    SS_SAMPLE_DUPLICATE,
    SS_SAMPLE_STALE,
    SS_SAMPLE_GAP,        /* Timers restarted; previous state retained unless a new valid qualification follows. */
    SS_SAMPLE_BAD_ADC,    /* Invalid reading: timers reset, retain state. */
    SS_SAMPLE_NOT_READY
} ss_sample_status;

typedef struct {
    uint32_t advisory_fast_ma;
    uint32_t advisory_sustained_ma;
    uint32_t fault_ma;
    uint32_t recovery_ma;
    uint32_t advisory_fast_ms;
    uint32_t advisory_sustained_ms;
    uint32_t fault_ms;
    uint32_t recovery_ms;
    uint32_t max_sample_gap_ms;
    uint32_t zero_mv;
    uint32_t adc_full_scale_mv;
} ss_config;

typedef struct {
    bool active;
    uint32_t elapsed_ms;
} ss_qualifier;

typedef struct {
    ss_config config;
    ss_current_state state;
    bool initialized;
    bool have_timestamp;
    uint32_t last_ms;
    bool sample_valid;
    bool reset_current_safe;
    uint32_t last_mean_mv;
    ss_qualifier fast, sustained, fault, recovery;
} ss_classifier;

ss_config ss_default_config(void);
bool ss_config_valid(const ss_config *config);
bool ss_init(ss_classifier *classifier, const ss_config *config);

/* Monotonic uint32_t millisecond timestamp, modulo wraparound. Observe a new
 * qualifying reading to START its timer; require the threshold to hold at
 * subsequent samples until the full duration elapses. Input gap handling
 * prevents counting missed samples as elapsed overload/recovery time.
 * The caller must handle non-OK status separately; a retained NORMAL is
 * not evidence that missing or invalid ADC data is safe. */
/* Batch must contain at least 16 valid ADC readings in mV. The exact
 * arithmetic mean (not the rounded display value) is used for comparisons.
 * Acquire the batch within each 1 ms sample interval per current channel.
 * Timestamp at completion; caller is responsible for hardware scheduling.
 * Any bad reading rejects the whole batch. */
ss_sample_status ss_update_adc_batch_mv(ss_classifier *classifier, uint32_t now_ms,
                                       const int32_t *readings_mv, size_t count);

/* Portable polling adapter: the callback obtains a calibrated ADC reading in
 * mV (return false on failed conversion). Call once per 1 ms sample per channel.
 * No specific platform ADC driver/timing is assumed. */
typedef bool (*ss_adc_read_mv_fn)(void *ctx, int32_t *out_mv);
ss_sample_status ss_capture_adc_mv(ss_classifier *classifier, uint32_t now_ms,
                                   ss_adc_read_mv_fn read_mv, void *ctx);

/* Explicit reset only after a valid, fresh batch at the supplied timestamp,
 * with magnitude <= recovery limit (6.5 A by default). No implicit reset
 * on recovery; invalid/stale/duplicate/gap batch forbids resetting. */
bool ss_reset_fault(ss_classifier *classifier, uint32_t now_ms);
const char *ss_state_name(ss_current_state state);
const char *ss_status_name(ss_sample_status status);

#endif
