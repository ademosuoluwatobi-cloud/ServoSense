"""Ideal PWM stalled winding comparison with actual ngspice transient.
A controlled voltage applies bus voltage in drive, 0 V in freewheel. A
controlled source models bus input current = switch state * winding current.
This is NOT a transistor-level H-bridge or actual switching/EMI model."""
from pathlib import Path
import csv, io, os, re, subprocess
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from numpy import trapezoid
p=Path(__file__).resolve().parent
os.environ["SPICE_LIB_DIR"]=r"C:\Program Files\KiCad\10.99\share\ngspice"
from PySpice.Spice.NgSpice.Shared import NgSpiceShared
NgSpiceShared.LIBRARY_PATH=r"C:\Program Files\KiCad\10.99\bin\ngspice.dll"
from PySpice.Spice.Netlist import Circuit
from PySpice.Unit import u_us,u_ms
h=(p/"servosense_timed_current.h").read_text()
def macro(name): return int(re.search(r"^#define\s+"+name+r"\s+(\d+)u?\b",h,re.M).group(1))
n=macro("SS_ADC_READINGS_PER_SAMPLE")
gain=macro("SS_MV_PER_AMP")
sustained=macro("SS_DEFAULT_ADVISORY_SUSTAINED_MS")
bus=24.0
duty=.2
frequency=20000
period=1/frequency
model="""* ServoSense R3.3 idealized 10A stall at 20% duty, 20kHz.
* E_back=0V stalled rotor, 0.4765ohm winding + 3.5mohm inline shunt,
* 200uH assumed motor inductance; total 0.48ohm. R and L illustrative,
* not measured motor data. Ideal unipolar PWM, synchronous slow decay
* zero voltage freewheel, no bus delivery in off interval, no switching loss.
* Old sensor: 3.5mohm supply-side shunt in equivalent separate 24V branch,
* not in series with motor model (avoids counting both shunts simultaneously).
* Input current is derived by conservation for ideal switching: PWM*I winding.
VGATE gate 0 PULSE(0 1 0 1n 1n 9.999u 50u)
VMAIN supply 0 DC 24
R_OLD_SHUNT supply bus_internal 0.0035
B_BUS_DRAW bus_internal 0 I=V(gate)*I(VMETER)
B_MOTOR drive 0 V=24*V(gate)
R_INLINE drive winding 0.0035
L_WIND winding mid 200u
R_WIND mid stall 0.4765
EMF stall meter DC 0
VMETER meter 0 DC 0
B_INLINE_ADC inline_adc 0 V=max(0,min(3.3,1.65+20*V(drive,winding)))
B_OLD_ADC old_adc 0 V=max(0,min(3.3,1.65+20*V(supply,bus_internal)))
.tran 0.2u 6m
.end
"""
# EMF is an independent voltage source, not an E-controlled source.
model=model.replace("EMF stall meter DC 0","VEMF stall meter DC 0")
(p/"stall_pwm_comparison.cir").write_text(model)
c=Circuit("ServoSense PWM locked rotor ideal switching equivalent")
c.raw_spice="\n".join(x for x in model.splitlines() if x and not x.startswith(("*",".tran",".end")))+"\n"
sim=c.simulator(temperature=25,nominal_temperature=25,simulator="ngspice-shared")
a=sim.transient(step_time=.2@u_us,end_time=6@u_ms)
t=np.asarray(a.time,dtype=float)
def arr(k): return np.asarray(a[k],dtype=float)
gate=arr("gate")
inline=(arr("drive")-arr("winding"))/.0035
old=(arr("supply")-arr("bus_internal"))/.0035
iv=arr("inline_adc"); ov=arr("old_adc")
# Near switching edges, adaptive solver residuals are finite (observed ~2.14 mA peak).
# Bound both maximum and time-integrated difference in the ideal conservation check.
residual=np.abs(old-gate*inline)
assert residual.max()<0.003
assert trapezoid(residual,t)/(t[-1]-t[0])<1e-6
# Evaluate time-weighted mean from 4ms to 5ms = exactly 20 PWM cycles.
# Interpolate exact boundaries so irregular adaptive time points do not bias mean.
lo,hi=.004,.005
sel=(t>lo)&(t<hi)
tt=np.r_[lo,t[sel],hi]
def window(v): return np.interp(tt,t,v)
def mean(v): return trapezoid(window(v),tt)/(hi-lo)
iavg,oavg=mean(inline),mean(old)
assert abs(iavg-10)<.02
assert abs(oavg-2)<.12
assert abs(mean(gate)-duty)<.001
assert np.max(np.abs(iv-(1.65+inline*gain/1000)))<1e-6
assert np.max(np.abs(ov-(1.65+old*gain/1000)))<1e-6
# 16 uniform midpoint ADC times in 1ms: 62.5us spacing, periodic phase repeats.
# Repeat this measured steady-state PWM interval to demonstrate the 2s timer,
# without claiming 2s of transient simulation or thermal modelling.
adc_t=lo+(np.arange(n)+.5)*(hi-lo)/n
inline_batch=np.rint(np.interp(adc_t,t,iv)*1000).astype(int)
old_batch=np.rint(np.interp(adc_t,t,ov)*1000).astype(int)
def replay(batch):
    data="".join(f"{j},0,"+",".join(map(str,batch))+"\n" for j in range(1,sustained+101))
    r=subprocess.run([str(p/"replay_timed_current.exe")],input=data,text=True,
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
    rows=list(csv.DictReader(io.StringIO(r.stdout)))
    assert all(x["status"]=="OK" and x["reset_request"]=="0" for x in rows)
    return rows
inrows,oldrows=replay(inline_batch),replay(old_batch)
assert all(r["state"]=="NORMAL" for r in inrows[:sustained])
assert all(r["state"]=="ADVISORY" for r in inrows[sustained:])
assert all(r["state"]=="NORMAL" for r in oldrows)
def avg_adcs(batch): return (batch.mean()-1650)/gain
with (p/"stall_pwm_transient.csv").open("w",newline="") as f:
    w=csv.writer(f)
    w.writerow(["time_s","PWM_gate","inline_winding_A","old_supply_A","inline_ADC_V","old_ADC_V"])
    w.writerows(zip(t,gate,inline,old,iv,ov))
with (p/"stall_pwm_sample_batch.csv").open("w",newline="") as f:
    w=csv.writer(f); w.writerow(["time_us_from_window_start","inline_ADC_mV","old_ADC_mV"])
    w.writerows(zip((adc_t-lo)*1e6,inline_batch,old_batch))
with (p/"stall_pwm_replay.csv").open("w",newline="") as f:
    w=csv.writer(f); w.writerow(["time_ms","inline_ADC_mV","inline_timed_state","old_ADC_mV","old_timed_state"])
    w.writerows([i["time_ms"],i["adc_mv"],i["state"],o["adc_mv"],o["state"]] for i,o in zip(inrows,oldrows))
summ=[
    "PASS - ngspice ideal PWM locked rotor comparison and actual compiled C steady-state replay",
    "Assumptions: 24 V bus, 20 kHz switching (50 us period), 20% duty (10 us on), stalled rotor back EMF = 0 V.",
    "Motor winding R=0.4765 ohm, L=200 uH; 3.5 milliohm in-line shunt gives total 0.48 ohm, L/R=0.4167 ms. Illustrative, not measured.",
    "Ideal unipolar drive/slow decay: winding receives 24 V on and 0 V freewheeling. Old supply sensor branch models ideal bus current PWM * winding current.",
    "Assume same nominal shunt gain 70 mV/A for comparison, centered at 1.65 V; no real-switch voltage drops, diode/driver losses, bus-capacitor dynamics or PWM rejection.",
    f"Actual ngspice simulation {len(t):,} adaptive points over {t[-1]*1000:.2f} ms.",
    f"Input-current conservation residual: max {residual.max()*1000:.3f} mA; time-weighted mean absolute {trapezoid(residual,t)/(t[-1]-t[0])*1e6:.3f} uA (adaptive switching solver tolerance).",
    f"Steady-state window [4,5] ms: true time-weighted inline mean {iavg:.4f} A (min {window(inline).min():.3f}, max {window(inline).max():.3f}); supply mean {oavg:.4f} A.",
    f"Measured on-duty mean {mean(gate)*100:.4f}% (target 20%); supply current is zero during ideal freewheel.",
    f"16 midpoint ADC readings per millisecond: inline sampled mean {avg_adcs(inline_batch):.4f} A; supply sampled mean {avg_adcs(old_batch):.4f} A.",
    "The 16-sample uniform cadence is 16 ksample/s (62.5us); not synchronized with the 20kHz PWM, so only four phases repeat and supply pulse sampling aliases.",
    f"Compiled C replay: repeated steady-state 1ms batch for {len(inrows)} ms; inline ADVISORY at {inrows[sustained]['time_ms']} ms (2s qualification); supply channel remains NORMAL.",
    "This demonstrates why the old supply-side sensor underreports winding current at partial duty in this ideal recirculating topology. The exact old reading is layout/PWM/sampling dependent.",
    "No 2s transient or validated thermal/hardware behavior: replay repeats steady-state model batch. MCU sampling, ADC calibration, PWM-synchronization, analog bandwidth, braking/regeneration and mechanical/thermal behavior need bench validation."
]
(p/"stall_pwm_summary.txt").write_text("\n".join(summ)+"\n")
print("\n".join(summ))
plt.style.use("seaborn-v0_8-whitegrid")
fig,axs=plt.subplots(3,1,figsize=(11.5,9.8),layout="constrained",
    gridspec_kw={"height_ratios":[1.1,1.5,1.3]})
axs[0].plot(t*1000,inline,label="In-line winding current",lw=1.5,color="#184a70")
axs[0].plot(t*1000,old,label="Old supply current",lw=.7,color="#a03d21",alpha=.65)
axs[0].set(xlabel="Time (ms)",ylabel="Current (A)",title="Actual 6 ms idealized transient")
axs[0].legend(loc="center left",bbox_to_anchor=(1.01,.5),ncol=1,frameon=False)
k=(t>=.004)&(t<=.00425)
axs[1].plot((t[k]-.004)*1e6,inline[k],label="In-line: winding current",color="#184a70",lw=2)
axs[1].plot((t[k]-.004)*1e6,old[k],label="Supply: pulsed current",color="#a03d21",lw=1.3)
axs[1].axhline(iavg,ls="--",color="#184a70",label=f"In-line mean {iavg:.2f} A")
axs[1].axhline(oavg,ls="--",color="#a03d21",label=f"Supply mean {oavg:.2f} A")
axs[1].set(xlabel="Time from steady-state window start (us)",ylabel="Current (A)",title="Five PWM cycles: 10 us ON / 40 us recirculation")
axs[1].legend(loc="center left",bbox_to_anchor=(1.01,.5),ncol=1,frameon=False)
x=np.arange(1,len(inrows)+1)
axs[2].step(x,[int(r["state"]=="ADVISORY") for r in inrows],where="post",lw=2,color="#184a70",label="In-line classifier")
axs[2].step(x,[int(r["state"]=="ADVISORY") for r in oldrows],where="post",lw=1.5,color="#a03d21",ls="--",label="Supply classifier")
axs[2].set(xlabel="Replay time (ms)",title="Compiled C playback of repeated steady-state sample batches",yticks=[0,1],yticklabels=["NORMAL","ADVISORY"],ylim=(-.15,1.25))
axs[2].axvline(sustained+1,ls=":",color="#184a70")
axs[2].legend(loc="center left",bbox_to_anchor=(1.01,.5),ncol=1,frameon=False)
fig.suptitle("ServoSense | 10 A stall at 20% PWM duty, 20 kHz\nIdeal switching equivalent + compiled classifier replay",fontweight="bold")
fig.savefig(p/"stall_pwm_comparison.png",dpi=170)
plt.close(fig)


