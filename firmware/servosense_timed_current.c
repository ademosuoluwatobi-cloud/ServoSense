#include "servosense_timed_current.h"
#include <limits.h>
#include <string.h>

ss_config ss_default_config(void) {
    ss_config c = {
        SS_DEFAULT_ADVISORY_FAST_MA, SS_DEFAULT_ADVISORY_SUSTAINED_MA,
        SS_DEFAULT_FAULT_MA, SS_DEFAULT_RECOVERY_MA,
        SS_DEFAULT_ADVISORY_FAST_MS, SS_DEFAULT_ADVISORY_SUSTAINED_MS,
        SS_DEFAULT_FAULT_MS, SS_DEFAULT_RECOVERY_MS,
        SS_DEFAULT_MAX_SAMPLE_GAP_MS, 1650u, 3300u
    };
    return c;
}

static bool valid_duration(uint32_t ms) {
    return ms > 0u && ms < 0x80000000u;
}

bool ss_config_valid(const ss_config *c) {
    uint64_t fault_num;
    if (!c) return false;
    if (!(c->recovery_ma > 0u &&
          c->recovery_ma < c->advisory_sustained_ma &&
          c->advisory_sustained_ma < c->advisory_fast_ma &&
          c->advisory_fast_ma < c->fault_ma)) return false;
    if (!valid_duration(c->advisory_fast_ms) ||
        !valid_duration(c->advisory_sustained_ms) ||
        !valid_duration(c->fault_ms) ||
        !valid_duration(c->recovery_ms) ||
        !valid_duration(c->max_sample_gap_ms)) return false;
    if (c->max_sample_gap_ms > c->advisory_fast_ms ||
        c->max_sample_gap_ms > c->advisory_sustained_ms ||
        c->max_sample_gap_ms > c->fault_ms ||
        c->max_sample_gap_ms > c->recovery_ms) return false;
    if (c->adc_full_scale_mv > INT32_MAX ||
        c->zero_mv == 0u || c->zero_mv >= c->adc_full_scale_mv) return false;
    fault_num = (uint64_t)c->fault_ma * SS_MV_PER_AMP;
    /* Ensure both polarities can actually exceed the fault setting. */
    if ((uint64_t)c->zero_mv * 1000u <= fault_num ||
        (uint64_t)(c->adc_full_scale_mv - c->zero_mv) * 1000u <= fault_num)
        return false;
    return true;
}

bool ss_init(ss_classifier *s, const ss_config *c) {
    ss_config copy;
    if (!s) return false;
    if (!ss_config_valid(c)) {
        memset(s, 0, sizeof *s);
        return false;
    }
    copy = *c; /* supports c aliasing s->config */
    memset(s, 0, sizeof *s);
    s->config = copy;
    s->state = SS_NORMAL;
    s->initialized = true;
    return true;
}

static void clear(ss_qualifier *q) {
    q->active = false;
    q->elapsed_ms = 0u;
}

static void clear_all(ss_classifier *s) {
    clear(&s->fast);
    clear(&s->sustained);
    clear(&s->fault);
    clear(&s->recovery);
}

/* Saturating elapsed counter, no arithmetic overflow over long overloads.
 * Only intervals between valid successive qualifying observations count. */
static bool qualify(ss_qualifier *q, bool condition, uint32_t dt,
                    uint32_t duration) {
    if (!condition) {
        clear(q);
        return false;
    }
    if (!q->active) {
        q->active = true;
        q->elapsed_ms = 0u;
        return false;
    }
    if (dt >= duration - q->elapsed_ms) q->elapsed_ms = duration;
    else q->elapsed_ms += dt;
    return q->elapsed_ms >= duration;
}

ss_sample_status ss_update_adc_batch_mv(ss_classifier *s, uint32_t now_ms,
                                       const int32_t *readings_mv, size_t count) {
    uint32_t dt = 0u;
    int64_t signed_delta;
    uint64_t sum_mv = 0u;
    uint64_t scale;
    size_t j;
    uint64_t magnitude_scaled;
    bool fast, sustained, fault, recovery;
    ss_sample_status status = SS_SAMPLE_OK;
    if (!s || !s->initialized) return SS_SAMPLE_NOT_READY;

    s->sample_valid = false;
    s->reset_current_safe = false;

    if (s->have_timestamp) {
        /* Unsigned subtraction permits the normal uint32 rollover, while
         * excluding backward/ambiguous steps of half the range or more. */
        dt = now_ms - s->last_ms;
        if (dt == 0u) return SS_SAMPLE_DUPLICATE;
        if (dt >= 0x80000000u) return SS_SAMPLE_STALE;
        if (dt > s->config.max_sample_gap_ms) {
            clear_all(s);
            dt = 0u;
            status = SS_SAMPLE_GAP;
        }
    }
    s->last_ms = now_ms;
    s->have_timestamp = true;

    if (!readings_mv || count < SS_ADC_READINGS_PER_SAMPLE ||
        count > SS_ADC_MAX_READINGS) {
        clear_all(s);
        return SS_SAMPLE_BAD_ADC;
    }
    for (j = 0; j < count; ++j) {
        if (readings_mv[j] < 0 ||
            (uint32_t)readings_mv[j] > s->config.adc_full_scale_mv) {
            clear_all(s);
            return SS_SAMPLE_BAD_ADC;
        }
        sum_mv += (uint32_t)readings_mv[j];
    }
    s->last_mean_mv = (uint32_t)((sum_mv + count / 2u) / count);
    signed_delta = (int64_t)sum_mv - (int64_t)s->config.zero_mv * (int64_t)count;
    scale = (uint64_t)SS_MV_PER_AMP * count;
    magnitude_scaled = (uint64_t)(signed_delta < 0 ? -signed_delta : signed_delta)
                       * 1000u;

    /* Strict boundary comparisons: >11A, >7A, >12.5A, and <6.5A.
     * Cross multiplication avoids truncating a near-threshold current.
     * Magnitude makes both current polarities behave identically. */
    fast = qualify(&s->fast,
                   magnitude_scaled > (uint64_t)s->config.advisory_fast_ma * scale,
                   dt, s->config.advisory_fast_ms);
    sustained = qualify(&s->sustained,
                        magnitude_scaled > (uint64_t)s->config.advisory_sustained_ma * scale,
                        dt, s->config.advisory_sustained_ms);
    fault = qualify(&s->fault,
                    magnitude_scaled > (uint64_t)s->config.fault_ma * scale,
                    dt, s->config.fault_ms);
    recovery = qualify(&s->recovery,
                       magnitude_scaled < (uint64_t)s->config.recovery_ma * scale,
                       dt, s->config.recovery_ms);

    /* FAULT is latched indefinitely; only ss_reset_fault can clear it.
     * ADVISORY still clears after the full 500 ms recovery qualification. */
    if (fault) s->state = SS_FAULT;
    else if (s->state == SS_ADVISORY && recovery) s->state = SS_NORMAL;
    else if ((fast || sustained) && s->state == SS_NORMAL) s->state = SS_ADVISORY;
    s->sample_valid = status == SS_SAMPLE_OK;
    s->reset_current_safe = s->sample_valid &&
        magnitude_scaled <= (uint64_t)s->config.recovery_ma * scale;
    return status;
}

ss_sample_status ss_capture_adc_mv(ss_classifier *s, uint32_t now_ms,
                                   ss_adc_read_mv_fn read_mv, void *ctx) {
    int32_t batch[SS_ADC_READINGS_PER_SAMPLE];
    size_t j;
    if (!s || !s->initialized) return SS_SAMPLE_NOT_READY;
    if (!read_mv) return ss_update_adc_batch_mv(s, now_ms, NULL, 0);
    for (j = 0; j < SS_ADC_READINGS_PER_SAMPLE; ++j) {
        if (!read_mv(ctx, &batch[j])) batch[j] = -1;
    }
    return ss_update_adc_batch_mv(s, now_ms, batch, SS_ADC_READINGS_PER_SAMPLE);
}

bool ss_reset_fault(ss_classifier *s, uint32_t now_ms) {
    if (!s || !s->initialized || s->state != SS_FAULT || !s->have_timestamp ||
        !s->sample_valid || s->last_ms != now_ms || !s->reset_current_safe) return false;
    clear_all(s);
    s->state = SS_NORMAL;
    return true;
}

const char *ss_state_name(ss_current_state state) {
    switch (state) {
        case SS_NORMAL: return "NORMAL";
        case SS_ADVISORY: return "ADVISORY";
        case SS_FAULT: return "FAULT";
    }
    return "UNKNOWN";
}

const char *ss_status_name(ss_sample_status status) {
    switch (status) {
        case SS_SAMPLE_OK: return "OK";
        case SS_SAMPLE_DUPLICATE: return "DUPLICATE";
        case SS_SAMPLE_STALE: return "STALE";
        case SS_SAMPLE_GAP: return "GAP";
        case SS_SAMPLE_BAD_ADC: return "BAD_ADC";
        case SS_SAMPLE_NOT_READY: return "NOT_READY";
    }
    return "UNKNOWN";
}
