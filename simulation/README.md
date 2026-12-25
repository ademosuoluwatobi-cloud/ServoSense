# ServoSense R3.3 — firmware and simulation review

**Status:** Desktop C11 diagnostic and ideal ngspice verification. Separate R3.3 work package, not a physical PCB test, hardware safety certification, or deployment to the Pico. R3.1 is unchanged.

## Configurable defaults

| State event | Magnitude criterion | Qualification |
| --- | --- | --- |
| Fast advisory | >11 A | 20 ms |
| Sustained advisory | >7 A | 2,000 ms |
| Fault | >12.5 A | 5 ms |
| Advisory recovery | <6.5 A | 500 ms |
| Fault reset | <=6.5 A | Explicit fresh valid reset only |

All thresholds, timing, nominal ADC full scale/zero, and max timestamp gap remain configurable through ss_config. Current magnitude is derived from the signed ADC batch mean and calibration (nominal 3.5 milliohm shunt and INA240A1 gain 20 V/V = 70 mV/A, zero 1.65V). Fast/sustained/fault and advisory recovery thresholds remain strict.

FAULT never clears automatically, even when current is low for longer than 500 ms. It is retained through invalid, missing or stale readings. An explicit ss_reset_fault(&classifier, now_ms) can clear an existing FAULT only if the same timestamp's full valid batch has an absolute mean no greater than the 6.5 A recovery threshold. Requests during either positive or negative excessive current, invalid data, a timestamp gap, a duplicate, backward or stale sample are refused. An accepted reset clears internal qualification timers and returns diagnostic state to NORMAL. The portable state machine does **not** command motor enable, and there is no implied restart of a real motor. A production hardware reset/rearm policy, a nonvolatile fault record if desired, watchdog, and independent protective shutdown would need system design and validation.

## ADC averaging and integration

1. Initialise independent ss_classifier instances per current channel and set calibrated zero/full scale.
2. Acquire at least 16 calibrated ADC readings per channel within each 1 ms interval; pass a valid array to ss_update_adc_batch_mv(&classifier, completion_ms, readings_mv, count) with a count between 16 and 1024. Each individual reading must be valid.
3. ss_capture_adc_mv() is a portable polling adapter that invokes the supplied ADC callback exactly 16 times per call; it relies on the caller/ADC driver to meet the 1 ms acquisition budget. It is not a Pico ADC implementation. Timing and synchronization can be provided by the eventual hardware acquisition layer.
4. The sum is calculated before averaging signed current. Internal threshold comparisons use the exact arithmetic mean, not the rounded mV displayed in logs. A 16-reading batch with one failed or out-of-range measurement is rejected in full.
5. Qualifiers count only valid successive timestamps. Default allowed gap is 2 ms; a larger gap restarts timers and retains state. To enforce no missing 1 ms sample, configure max gap to 1 ms. Wraparound supported; duplicates/stale timestamps do not advance timers. Invalid batches are not evidence of safe current.
6. The host PWM replay shows the potential for aliasing when the 16 readings are uniformly spaced; the actual MCU analog bandwidth, acquisition timing and PWM phase require verification. Signed averaging may mask bidirectional ripple; hardware current protection is independent and is not replaced by the diagnostic.

The nominal positive-only untimed comparator remains separate from software FAULT/advisory classification. Its nominal divider is 2.417582 V (~10.965 A); it can assert on positive spikes that the timed classifier rejects. Reverse diagnostic detection uses ADC; no hardware trip characterization is claimed.

## Reproduction

From the R33 folder, using GCC C11:

    gcc -std=c11 -Wall -Wextra -Werror -pedantic -O2 servosense_timed_current.c test_timed_current.c -o test_timed_current.exe
    .\test_timed_current.exe
    gcc -std=c11 -Wall -Wextra -Werror -pedantic -O2 servosense_timed_current.c replay_timed_current.c -o replay_timed_current.exe
    python run_timed_simulation.py
    python run_stall_pwm_simulation.py

Use the tool environment containing PySpice, NumPy and Matplotlib, and the installed KiCad ngspice DLL (paths at top of Python scripts). The tests and replays must be built from these same sources. The two scripts share thresholds and sample count from the C header. PySpice warned about missing spinit and ngspice v46 support; both actual simulations completed and assertions passed. Binaries are not required in the archive; compile from source.

## Verified regression

- **18/18** desktop unit cases: short severe and moderate spike rejection; fast/sustained and reverse advisory/fault; fault latching; explicit safe reset; rejection above +/-6.5 A and with invalid/missing/duplicate/stale/gap data; exact threshold and fractional comparison; averaging, sample-count validation, callback count; rollover and saturation; calibrated timings.
- **60,264** adaptive ngspice transient points and **6,000 × 16 = 96,000** interpolated integer-mV ADC readings, replayed through the actual compiled C batch API. The 1ms stamp denotes the end of an acquisition interval; step starts at integer time, and the first whole affected batch ends 1ms later. All 12 expected transitions matched. Unsafe reset at 3807ms refused, FAULT held well beyond 500ms, explicit safe requests at 4600/5350/5950ms accepted.
- Updated plots place legends outside the plot areas. CSVs include all 16 ADC values and explicit reset request/acceptance per interval.

### PWM locked-rotor comparison

A **separate actual 6ms ngspice transient** (33,321 adaptive points) models ideal unipolar PWM with slow-decay recirculation. Assumptions: 24V, 20 kHz (50us period), 20% duty (10us ON), stalled rotor back EMF 0V, winding resistance 0.4765 ohm, illustrative winding inductance 200uH, 3.5 milliohm inline shunt. Total R=0.48 ohm, L/R=0.4167ms. Nominal cycle-average applied voltage = 4.8V, so steady stall current = 10 A. The in-line sensor sees the winding throughout the PWM cycle; the supply sensor only sees drive pulses (modeled equivalent PWM gate * winding current). The two shunts are separately modeled rather than both being placed in the power circuit.

Time-weighted current at steady state (4–5ms):
- In-line: **9.9999 A mean**, 9.525–10.486 A ripple.
- Old supply-side equivalent: **2.0009 A mean**.
- Uniform 16 ADC sample mean: **10.0080 A inline**, **2.5321 A supply**. The 16kHz sample frequency aliases the 20kHz PWM pulse train; this particular phase set should not be interpreted as general supply-side measurement accuracy.

To test the 2s qualifier without pretending to simulate motor heating over that interval, the observed steady-state batch was repeated for 2,100ms through the compiled C classifier. In-line reaches ADVISORY at 2001ms (2,000ms after first full batch); supply remains NORMAL.

Assumptions are illustrative, **not measured motor parameters**. There is no manufacturer motor, driver, or INA240 model, real switching/diode losses, bus capacitor recirculation, regen/braking, PWM rejection, EMI, ADC noise or calibration, board temperature, hardware validation, or actual deployment. The results demonstrate the diagnostic sampling and sensor-location distinction under the stated idealized recirculation condition, not guaranteed behavior at all duty cycles/topologies.

## Contents

- servosense_timed_current.h/.c, test_timed_current.c, replay_timed_current.c: original source for diagnostic/replay tests.
- host_test_results.txt, simulation_summary.txt, simulation_trace.csv, simulation_transitions.csv, simulation_reset_requests.csv: actual test outputs.
- servosense_timed_behavioral.cir, run_timed_simulation.py, two timed_classifier_*.png figures.
- stall_pwm_comparison.cir, run_stall_pwm_simulation.py, stall_pwm_summary.txt, stall_pwm_transient.csv, stall_pwm_sample_batch.csv, stall_pwm_replay.csv, stall_pwm_comparison.png.
