"""Run ideal bidirectional shunt/sense transient in ngspice, then replay sampled mV
through the actual C classifier executable. No physical hardware or vendor IC model."""
from pathlib import Path
import os, csv, io, re, subprocess
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

p = Path(__file__).resolve().parent
os.environ["SPICE_LIB_DIR"] = str(Path(r"C:\Program Files\KiCad\10.99\share\ngspice"))
from PySpice.Spice.NgSpice.Shared import NgSpiceShared
NgSpiceShared.LIBRARY_PATH = r"C:\Program Files\KiCad\10.99\bin\ngspice.dll"
from PySpice.Spice.Netlist import Circuit
from PySpice.Unit import u_us, u_ms

# One source of truth: default classifier configuration in the C header.
h = (p / "servosense_timed_current.h").read_text()
def macro(name):
    return int(re.search(r"^#define\s+"+name+r"\s+(\d+)u?\b",h,re.M).group(1))
fast_ma=macro("SS_DEFAULT_ADVISORY_FAST_MA")
slow_ma=macro("SS_DEFAULT_ADVISORY_SUSTAINED_MA")
fault_ma=macro("SS_DEFAULT_FAULT_MA")
recovery_ma=macro("SS_DEFAULT_RECOVERY_MA")
fast_ms=macro("SS_DEFAULT_ADVISORY_FAST_MS")
slow_ms=macro("SS_DEFAULT_ADVISORY_SUSTAINED_MS")
fault_ms=macro("SS_DEFAULT_FAULT_MS")
recovery_ms=macro("SS_DEFAULT_RECOVERY_MS")
gain_mv_per_a=macro("SS_MV_PER_AMP")

# Test profile designed for the defaults, transitions complete at each integer ms
# using a 1 microsecond linear ramp rather than a singular ideal time step.
profile = [
    (0,3.0),
    (100,14.0),(103,3.0),      # short severe spike, under 5ms
    (200,11.8),(219,3.0),      # short fast-advisory spike, under 20ms
    (300,11.5),(330,6.7),      # 20ms advisory, then hysteresis band
    (400,6.0),                # recovery eligible
    (1000,8.0),(3200,6.0),    # 2s sustained >7A, recovery
    (3800,-13.5),(3810,-6.0), # reverse fault, recovery
    (4050,-6.5),(4060,-6.4),  # exactly 6.5A interrupts recovery
    (4700,-11.5),(4760,-13.0),# reverse advisory then fault
    (4800,5.0),               # recovery
    (5400,13.5),(5410,4.0),   # positive fault, recovery
    (6000,4.0)
]
pwl=[(0,profile[0][1])]
for (t,i),(_,prev) in zip(profile[1:],profile[:-1]):
    if t>0: pwl.append((t-0.001,prev))
    pwl.append((t,i))
pwl_text=" ".join(f"{t/1000:.9f} {i:.4f}" for t,i in pwl)
model=f"""* ServoSense R3.3 ideal bidirectional transient. NOT a vendor/thermal model.
* Rshunt 3.5mOhm, INA240A1 gain 20, 1.65V nominal zero, 3.3V ADC range.
* Positive-only hardware comparator illustrated using R107=1k, C117=100n,
* 3.65k/10k nominal divider and 100n threshold cap. Comparator not a timed state.
* Timings after sampling at 1ms are evaluated in actual compiled C replay.
* Default ADC magnitude thresholds: fast >{fast_ma}mA/{fast_ms}ms,
* sustained >{slow_ma}mA/{slow_ms}ms, fault >{fault_ma}mA/{fault_ms}ms,
* recovery <{recovery_ma}mA/{recovery_ms}ms.
VMAIN supply 0 DC 24
VLOGIC vlogic 0 DC 3.3
RSHUNT supply load 0.0035
ILOAD load 0 PWL({pwl_text})
BAMP sense 0 V = max(0,min(3.3,1.65+20*V(supply,load)))
RFILTER sense filtered 1000
CFILTER filtered 0 100n
RUP vlogic threshold 3650
RDOWN threshold 0 10000
CTHRESH threshold 0 100n
BCOMP cmp_raw 0 V = 3.3*(V(filtered)>V(threshold))
.tran 100u 6
.end
"""
(p/"servosense_timed_behavioral.cir").write_text(model,encoding="utf-8")

circuit=Circuit("ServoSense timed bidirectional sense diagnostic")
circuit.raw_spice="\n".join(x for x in model.splitlines() if x and not x.startswith(("*",".tran",".end")))+"\n"
sim=circuit.simulator(temperature=25,nominal_temperature=25,simulator="ngspice-shared")
a=sim.transient(step_time=100@u_us,end_time=6000@u_ms)
time=np.asarray(a.time,dtype=float)
def arr(node): return np.asarray(a[node],dtype=float)
raw_current=(arr("supply")-arr("load"))/0.0035
# Each timestamp is the end of a 1ms interval. Interpolate the actual
# ngspice transient at 16 uniformly spaced midpoint times inside that interval.
# No synthetic noise added. The states are computed by the compiled C batch API.
n=macro("SS_ADC_READINGS_PER_SAMPLE")
t_ms=np.arange(1,6001,dtype=int)
sample_time_ms=t_ms[:,None]-1+(np.arange(n)+.5)/n
def sample(vec):
    return np.interp(t_ms/1000,time,vec)
def batches(vec):
    return np.interp(sample_time_ms/1000,time,vec)
current=batches(raw_current).mean(axis=1)
amp=batches(arr("sense")).mean(axis=1)
filtered=sample(arr("filtered"))
vthreshold=sample(arr("threshold"))
cmp=sample(arr("cmp_raw"))
adc_batches=np.rint(batches(arr("sense"))*1000.0).astype(int)
adc=(adc_batches.sum(axis=1)+n//2)//n
assert abs(current.max()-14.0)<0.001
assert abs(current.min()+13.5)<0.001
assert np.max(np.abs(amp-(1.65+current*gain_mv_per_a/1000)))<1e-5
assert np.max(np.abs(vthreshold-3.3*10000/13650))<1e-5

# A reset is an explicit test stimulus, never an automatic consequence of the
# recovery timer. First request during reverse overload must be denied.
requests={3807,4600,5350,5950}
data="".join(f"{t},{int(t in requests)},"+",".join(map(str,row))+"\n"
             for t,row in zip(t_ms,adc_batches))
proc=subprocess.run([str(p/"replay_timed_current.exe")],input=data,text=True,
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
replay=list(csv.DictReader(io.StringIO(proc.stdout)))
assert len(replay)==len(t_ms)
assert all(int(r["time_ms"])==int(t) and int(r["adc_mv"])==int(mv)
           for r,t,mv in zip(replay,t_ms,adc))
assert all(r["status"]=="OK" for r in replay)
states=[r["state"] for r in replay]
by_t={int(t):r for t,r in zip(t_ms,replay)}
transitions=[(int(t_ms[i]),s) for i,s in enumerate(states) if i==0 or s!=states[i-1]]
expected=[
    (1,"NORMAL"), (301+fast_ms,"ADVISORY"), (401+recovery_ms,"NORMAL"),
    (1001+slow_ms,"ADVISORY"), (3201+recovery_ms,"NORMAL"),
    (3801+fault_ms,"FAULT"), (4600,"NORMAL"),
    (4701+fast_ms,"ADVISORY"), (4761+fault_ms,"FAULT"),
    (5350,"NORMAL"), (5401+fault_ms,"FAULT"), (5950,"NORMAL")
]
assert transitions==expected, f"Observed {transitions}\nExpected {expected}"
assert all(by_t[t]["state"]=="NORMAL" for t in range(1,301+fast_ms))
assert all(by_t[t]["state"]=="FAULT" for t in range(3806,4600))
assert by_t[3807]["reset_accepted"]=="0"
assert all(by_t[t]["reset_accepted"]=="1" for t in [4600,5350,5950])
assert cmp[100]>2.0 and by_t[101]["state"]=="NORMAL"
assert cmp[3805]<0.1 and by_t[3806]["state"]=="FAULT"

with (p/"simulation_trace.csv").open("w",newline="",encoding="utf-8") as f:
    w=csv.writer(f)
    w.writerow(["time_ms","mean_load_current_A","mean_ideal_amp_V","filtered_comp_input_V",
                "comp_threshold_V","raw_positive_comp_V","mean_ADC_mV_display",
                "timed_state","status","reset_request","reset_accepted"]+
                [f"adc_mV_{i+1}" for i in range(n)])
    for t,i,v,vf,vth,co,mv,r,row in zip(t_ms,current,amp,filtered,vthreshold,cmp,adc,replay,adc_batches):
        w.writerow([int(t),f"{i:.6f}",f"{v:.6f}",f"{vf:.6f}",f"{vth:.6f}",
                    f"{co:.6f}",int(mv),r["state"],r["status"],r["reset_request"],r["reset_accepted"],*row])
with (p/"simulation_transitions.csv").open("w",newline="",encoding="utf-8") as f:
    w=csv.writer(f); w.writerow(["time_ms","observed_state","expected_state"])
    w.writerows((t,s,es) for (t,s),(_,es) in zip(transitions,expected))
with (p/"simulation_reset_requests.csv").open("w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=["time_ms","adc_mv","state","status","reset_request","reset_accepted"])
    w.writeheader(); w.writerows(by_t[t] for t in sorted(requests))

summ=[
    "PASS - actual ngspice transient and compiled C batch classifier replay",
    f"Adaptive ngspice transient points: {len(time):,}; replayed {len(t_ms):,} 1ms batches ({len(t_ms)*n:,} interpolated ADC readings).",
    f"Ideal mean-current range: {current.min():.3f} A to {current.max():.3f} A.",
    f"Nominal mean-sense range: {amp.min():.3f}-{amp.max():.3f} V; 1.65 V zero; 70 mV/A.",
    "One batch represents the preceding millisecond. Step begins at integer ms; the first fully affected average completes one ms later.",
    f"Positive-only comparator divider: {vthreshold[0]:.6f} V (~{(vthreshold[0]-1.65)*1000/gain_mv_per_a:.3f} A).",
    "Short +14 A 3 ms spike and +11.8 A 19 ms spike both remain NORMAL.",
    "Fast advisory at 321 ms; 500 ms recovery at 901 ms.",
    "Sustained +8 A advisory at 3001 ms; recovery at 3701 ms.",
    "Reverse fault at 3806 ms. Reset at 3807 ms refused during overload.",
    "FAULT remained latched after more than 500 ms below recovery threshold; explicit safe reset at 4600 ms accepted.",
    "Reverse advisory/fault at 4721/4766 ms; explicit reset at 5350 ms accepted.",
    "Positive fault at 5406 ms; explicit reset at 5950 ms accepted.",
    "Every observed transition equals expected default timing:",
]
summ.extend(f"  {t:4d} ms -> {s}" for t,s in transitions)
summ.extend([
    "Raw positive comparator asserts on short positive spikes and does not detect negative excursions.",
    "Ideal bipolar current profile, ideal shunt/amplifier and interpolated ADC values. No MCU deployment or physical validation.",
])
(p/"simulation_summary.txt").write_text("\n".join(summ)+"\n",encoding="utf-8")
print("\n".join(summ))

# Figures from observed trace, not generated/mock measurements.
plt.style.use("seaborn-v0_8-whitegrid")
state_num=np.array([{"NORMAL":0,"ADVISORY":1,"FAULT":2}[s] for s in states])
fig,axs=plt.subplots(3,1,figsize=(11.8,7.6),sharex=True,layout="constrained",
                     gridspec_kw={"height_ratios":[1.5,1.1,1]})
x=t_ms/1000
axs[0].plot(x,current,color="#184a70",lw=1.5,label="Ideal signed current")
for v,color,label in [(fault_ma/1000,"#b91c1c","Fault >12.5 A"),
                      (fast_ma/1000,"#c77700","Fast advisory >11 A"),
                      (slow_ma/1000,"#64748b","Sustained >7 A"),
                      (recovery_ma/1000,"#16803c","Recovery <6.5 A")]:
    axs[0].axhline(v,ls="--",lw=.8,color=color,alpha=.9,label=label)
    axs[0].axhline(-v,ls="--",lw=.8,color=color,alpha=.9)
axs[0].legend(loc="lower center",bbox_to_anchor=(0.5,1.01),ncol=3,fontsize=8,frameon=False)
axs[0].set_ylabel("Current (A)")
axs[1].plot(x,amp,color="#116454",lw=1.4,label="Nominal INA240A1 output")
axs[1].plot(x,filtered,color="#6b7280",lw=.8,alpha=.8,label="Comparator RC input")
axs[1].axhline(1.65,color="#64748b",ls=":",lw=1,label="Zero current")
axs[1].axhline(vthreshold[0],color="#9a3412",ls="--",lw=1,label="Positive comparator threshold")
axs[1].legend(loc="lower center",bbox_to_anchor=(0.5,1.01),ncol=2,fontsize=8,frameon=False)
axs[1].set_ylabel("Voltage (V)")
axs[2].step(x,state_num,where="post",color="#222f60",lw=1.6,label="Timed C state")
axs[2].fill_between(x,0,state_num,where=state_num==1,step="post",color="#f59e0b",alpha=.20)
axs[2].fill_between(x,0,state_num,where=state_num==2,step="post",color="#dc2626",alpha=.16)
axs[2].set_yticks([0,1,2],["NORMAL","ADVISORY","FAULT"])
axs[2].set_ylim(-.15,2.25)
axs[2].set_xlabel("Time (s)")
for tt,ss in transitions[1:]:
    for ax in axs: ax.axvline(tt/1000,ls=":",lw=.55,color="#475569",alpha=.6)
for tt in sorted(requests):
    axs[2].axvline(tt/1000,ls="--",lw=.9,color="#00856a")
axs[2].set_title("Dashed green vertical = explicit reset request",fontsize=9)
fig.suptitle("ServoSense | Actual ideal ngspice transient + timed C replay\n"
             "Bidirectional diagnostic, 3.5 mΩ shunt, 16 readings per 1 ms batch; simulation only",fontweight="bold")
fig.savefig(p/"timed_classifier_overview.png",dpi=180); plt.close(fig)

fig,axs=plt.subplots(2,2,figsize=(12.0,6.8),layout="constrained")
windows=[
    (90,130,"3 ms severe spike: no timed trip"),
    (185,350,"19 ms spike rejected; 20 ms advisory"),
    (3785,3830,"Reverse fault after 5 ms"),
    (3980,4650,"Fault remains latched; explicit reset at 4600 ms")
]
for ax,(lo,hi,title) in zip(axs.flat,windows):
    keep=(t_ms>=lo)&(t_ms<=hi)
    ax.step(t_ms[keep],current[keep],where="post",color="#184a70",label="Current (A)")
    ax.axhline(0,color="#64748b",lw=.7)
    ax.set_ylabel("Signed current (A)",color="#184a70")
    ax.set_xlabel("Time (ms)")
    ax.set_title(title,fontsize=10,fontweight="bold")
    ay=ax.twinx()
    ay.step(t_ms[keep],state_num[keep],where="post",color="#a61e3e",lw=1.5,label="Timed state")
    ay.set_yticks([0,1,2],["N","A","F"]); ay.set_ylim(-.15,2.2)
    for tt,ss in transitions:
        if lo<tt<hi:
            ax.axvline(tt,ls=":",color="#a61e3e",lw=1)

    
from matplotlib.lines import Line2D
fig.legend([Line2D([],[],color="#184a70",lw=1.5),Line2D([],[],color="#a61e3e",lw=1.5)],
           ["Mean current (A)","Timed state"],loc="outside lower center",ncol=2,fontsize=9,frameon=False)
fig.suptitle("Timing detail | Recorded simulation trace and actual C state transitions\n"
             "N=normal · A=advisory · F=fault",fontweight="bold")
fig.savefig(p/"timed_classifier_timing_details.png",dpi=180); plt.close(fig)
