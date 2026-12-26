<div align="center">

# ServoSense

### Robotic Manipulator Controller

**OpenEDA Challenge 2026–27 · Robotics & Autonomous Systems · Revision R3.3**

![ServoSense project presentation thumbnail](docs/ServoSense_Thumbnail.png)

[![KiCad](https://img.shields.io/badge/KiCad-10.0.9-314CB0?style=for-the-badge&logo=kicad)](hardware/Placement_Rev31.kicad_pro)
[![Raspberry Pi Pico](https://img.shields.io/badge/Raspberry%20Pi-Pico-A22846?style=for-the-badge&logo=raspberrypi)](#design-at-a-glance)
[![ngspice](https://img.shields.io/badge/ngspice-Transient%20Simulation-0D9488?style=for-the-badge)](simulation/README.md)
[![C11](https://img.shields.io/badge/C11-18%2F18%20Host%20Tests-2D8659?style=for-the-badge&logo=c)](firmware/host_test_results.txt)
[![YouTube](https://img.shields.io/badge/YouTube-Full%20Demo-FF0000?style=for-the-badge&logo=youtube)](https://youtu.be/8wqOjBK1fr8)
[![Design report](https://img.shields.io/badge/Documentation-Project%20Report-2563EB?style=for-the-badge)](docs/ServoSense_Project_Documentation.pdf)
[![Verification](https://img.shields.io/badge/Verification-Software%20Checks-475569?style=for-the-badge)](docs/ServoSense_Verification.md)

**A 24 V, dual-channel brushed DC motor controller featuring bidirectional inline winding-current sensing, time-qualified overload diagnostics and four servo interfaces.**

Designed by **Oluwatobi Peter Ademosu**

[Live project video](#full-video-demonstration) · [PCB views](#design-at-a-glance) · [Simulation results](#simulation-and-movement) · [Verified outcomes](#verified-outcomes) · [Editable hardware](#open-the-editable-hardware)

</div>

## Full video demonstration

https://github.com/user-attachments/assets/5275c322-422b-4be6-bf68-4368b510bd44

*Play the full 3:53 demonstration directly here, or [watch the original 1080p version on YouTube](https://youtu.be/8wqOjBK1fr8).*

> [!IMPORTANT]
> **Design and simulation prototype.** The PCB has not been manufactured or bench tested. 10 A per motor is a calculated design target; 7 A is the provisional continuous limit until the cooling is tested. The diagnostic code has passed host tests, not a deployment to a Raspberry Pi Pico.

## Why ServoSense?

A stalled brushed DC motor can draw a much larger winding current than a conventional supply-side sensor indicates during low-duty PWM, because current continues circulating in the winding during slow-decay freewheel. ServoSense places its current sensor **in line with the motor winding** so the diagnostic can observe that recirculating current.

The controller combines two brushed DC motor channels, four servo interfaces, a camera header, onboard voltage rails and current monitoring. It is designed as a teaching and research controller for manipulator applications.

## Design at a glance

| Feature | Design value |
|---|---|
| Main supply | 24 V DC |
| Motor channels | Two, calculated 10 A target each; provisional 7 A continuous |
| Servo interfaces | Four |
| Onboard voltage rails | 12 V, 5 V and 3.3 V |
| Bidirectional current sensing | 70 mV/A nominal, centered at 1.65 V |
| PCB | Four copper layers; 133 schematic components, 81 named nets |
| Controller | Raspberry Pi Pico (not Pico W) |
| CAD tool | KiCad 10.0.9 compatible stored-v2 design |

![Actual ServoSense PCB 3D render](docs/Views/ServoSense_R33_3D.png)

*CAD render of the actual accepted PCB design, not a photograph of fabricated hardware.*

| Front copper | Back copper |
|---|---|
| ![F.Cu](docs/Views/ServoSense_R33_F_Cu.png) | ![B.Cu](docs/Views/ServoSense_R33_B_Cu.png) |
| [Inner copper 1](docs/Views/ServoSense_R33_In1_Cu.png) | [Inner copper 2](docs/Views/ServoSense_R33_In2_Cu.png) |

[Open the editable KiCad project](hardware/Placement_Rev31.kicad_pro) · [Bill of materials](docs/ServoSense_R33_BOM.csv) · [Electrical and physical verification](docs/ServoSense_Verification.md#1-kicad-checks)

## Simulation and movement

![ServoSense CAD illustration and simulated overload](docs/ServoSense_Simulation_Preview.gif)

*CAD illustration and simulated overload; not bench footage.*

The full video above contains a CAD illustration of the Aurora Robotics arm and simulated overload behavior. The arm illustrates the use case; ServoSense has not been physically connected to it.

### 1. Inline current versus supply current

**Key observation:** the simulated in-line winding current is approximately 5× the ideal supply-side equivalent at 20% PWM duty in this specific illustrative locked-rotor case.

![Measured simulated PWM comparison plot](simulation/stall_pwm_comparison.png)

For the illustrative locked rotor case (24 V, 20 kHz, 20% duty), ngspice produced **9.9999 A** mean winding current versus **2.0009 A** mean ideal supply-side equivalent. This illustrates why sensor position matters. A repeated steady-state batch replay raises the inline diagnostic advisory after its 2 s qualifier; it does not imply a 2 s thermal simulation. [Model assumptions and actual output](simulation/stall_pwm_summary.txt).

### 2. Distinguishing spikes from sustained overload

![Actual timed classifier simulation plot](simulation/timed_classifier_overview.png)

The C11 diagnostic qualifies advisory/fault thresholds over time, averages 16 ADC readings per batch, retains a latched fault and rejects unsafe resets. [Timing details](simulation/timed_classifier_timing_details.png) · [Recorded output](simulation/simulation_summary.txt) · [Host regression tests](firmware/host_test_results.txt). The analog comparator remains a separate positive-current advisory path.

## Verified outcomes

| Verification | Result |
|---|---:|
| KiCad schematic ERC | 0 violations |
| KiCad PCB DRC | 0 errors; 13 warnings |
| Unconnected items | 0 |
| Electrical membership | 81/81 nets · 415/415 pin nodes |
| Host C11 regression | 18/18 passed |
| Timed transient replay | 60,264 adaptive points · 96,000 ADC readings |
| Locked-rotor PWM transient | 33,321 adaptive points |

Native KiCad schematic-parity also reports 154 non-electrical metadata/board-only/BOM-attribute warnings. All reported categories and the exact frozen PCB SHA are documented in the [verification record](docs/ServoSense_Verification.md). Warning counts, cooling, ADC calibration, safe motor integration and actual thermal behavior must be evaluated before manufacturing or hardware operation.

[Full verification record](docs/ServoSense_Verification.md) · [Host tests](firmware/host_test_results.txt) · [Reproduce the simulations](simulation/README.md)

## Repository structure

```text
hardware/      Editable six-sheet KiCad project, PCB and local footprints
firmware/      Portable C11 diagnostic, replay/test code and results
simulation/    Two ngspice circuits, Python scripts, traces and plots
docs/          PDF report, BOM, actual views and verification summary
```

### Open the editable hardware

1. Download or clone the repository.
2. Open [`hardware/Placement_Rev31.kicad_pro`](hardware/Placement_Rev31.kicad_pro) with KiCad 10.0.9 (the original development filenames are retained).
3. Examine the PCB as supplied and its six editable schematic sheets. **Do not refill zones**: a separate refill variant was rejected because it changed stored copper.
4. Refer to the [BOM](docs/ServoSense_R33_BOM.csv) and [design report](docs/ServoSense_Project_Documentation.pdf) before interpreting or reusing any hardware assumptions.

### Reproduce the desktop tests

Copy `firmware/` and `simulation/` files into a single scratch directory: archived scripts expect the C header and replay executable beside them. Follow the [reproduction instructions](simulation/README.md) using GCC C11, PySpice, NumPy, Matplotlib and ngspice. The archived scripts use historical KiCad 10.99 Windows ngspice paths; adapt those paths in your scratch copy if needed. Do not modify the frozen reference design or interpret ideal simulation as bench validation.

## Agent-EDA and attribution

Agent-EDA contributed the initial architecture, component research, a simple simulator probe and preliminary editable schematic test circuits. The final engineering design, independent checks and simulations used other tools and author review. The later bounded Agent-EDA review attempts yielded no new engineering outputs. See the [verification and attribution record](docs/ServoSense_Verification.md#3-agent-eda-provenance) for an accurate breakdown.

**Author:** Oluwatobi Peter Ademosu  
Electrical & Electronics Engineer · Embedded Systems · Robotics · Edge AI

[Portfolio](https://oluwatobiademosu.lovable.app/) · [GitHub profile](https://github.com/ademosuoluwatobi-cloud) · [YouTube demo](https://youtu.be/8wqOjBK1fr8)

This is an individual OpenEDA Challenge entry. Aurora Robotics arm imagery is used as an illustration of the application context. Original source is published for inspection; no license granting reuse rights has been selected.
