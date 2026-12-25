# ServoSense verification record - R3.3

**Author:** Oluwatobi Peter Ademosu  
**Scope:** software-based engineering verification only; no fabricated board, driven motor, thermal test, calibrated measurement or MCU deployment.

## 1. KiCad checks

Fresh KiCad 10.0.9 CLI checks were repeated on an isolated copy of the accepted, already-filled stored-v2 PCB on 25 December 2026. No zone refill or board save was requested. Input SHA-256 remained byte-identical after checks.

| Check | Actual result |
|---|---:|
| Electrical rules (ERC) | 0 violations across 6 sheets |
| Physical DRC | 0 errors, 13 warnings |
| Unconnected items | 0 |
| Native schematic-parity check | 154 warnings, 0 errors (see categories below) |
| Independent electrical netlist membership | 81/81 nets, 415/415 assigned pin nodes and 133/133 components match the accepted baseline |

The 13 DRC warnings were 7 library footprint mismatches, 4 isolated copper items and 2 copper slivers. Native schematic parity warnings were 133 footprint/symbol metadata field mismatches, 12 extra footprints for board-only mounting holes and 9 footprint/symbol attributes for BOM-excluded test points. The exported electrical netlist matched the earlier accepted named-net memberships exactly; warning categories did not change.

Accepted board SHA-256: `8d8c2be99ddab7efec3689a0375444cc16229b05ae253a0c91601d0caabf6e91`. The earlier separate refill test changed copper geometry and was rejected. The accepted board uses its stored fill; no manufacturing release is claimed. Geometry and drill checks on this exact stored hash found no material pre-refill discrepancy within rounding.

To repeat the same check from `hardware/`, with KiCad 10.0.9 installed and project-local footprints available:

```text
kicad-cli sch erc --format json --severity-all -o ERC.json Placement_Rev31.kicad_sch
kicad-cli pcb drc --format json --severity-all --schematic-parity -o DRC_parity.json Placement_Rev31.kicad_pcb
kicad-cli sch export netlist --format kicadxml -o netlist.xml Placement_Rev31.kicad_sch
```

Do not supply `--refill-zones` or `--save-board` for this check. The development filename is retained in the editable project. Original logs and full private contest verification are intentionally not published here.

## 2. Host C and ngspice

- [18/18 host C11 regression cases](../firmware/host_test_results.txt) passed.
- [Timed bipolar current replay](../simulation/simulation_summary.txt): 60,264 adaptive ngspice transient points, 6,000 one-millisecond batches, 96,000 interpolated ADC readings. All 12 expected state transitions observed, including explicitly latched faults, refused unsafe reset and accepted safe reset.
- [Locked-rotor PWM comparison](../simulation/stall_pwm_summary.txt): 33,321 adaptive transient points over 6 ms with 24 V bus, 20 kHz PWM, 20% duty and illustrative 0.4765-ohm winding/200-uH inductance. Time-weighted steady-state mean winding current 9.9999 A in line versus 2.0009 A ideal supply-side equivalent. The 2 s diagnostic qualification used repeated steady-state ADC batches, not a 2 s motor thermal simulation.

The positive-only comparator and portable state classifier are different diagnostic paths. Neither constitutes independently certified hardware shutdown. PWM/ADC alignment, calibration, regeneration, thermal margin, switching losses, EMI, actual motor parameters and safe motor-control integration remain unverified.

## 3. Agent-EDA provenance

Agent-EDA contributed the initial architecture, component research (INA240, MCP6561 and fuse-holder family 178.6165), a successful basic RC simulator probe and five editable preliminary schematic test circuits that still contained ERC errors. It did not produce or verify the final circuit board. Other deterministic generation, KiCad-file placement/routing, Circuit Synth, C/Python, ngspice and engineering review produced the accepted R3.3 design, schematic, firmware test and simulation evidence. Late December 25 Agent-EDA review attempts failed before producing new engineering artifacts; no successful model review, final routing or simulation result is attributed to those attempts. The contest package preserves actual preliminary files and redacted attribution evidence separately.

See also [the project report](ServoSense_Project_Documentation.pdf), [BOM](ServoSense_R33_BOM.csv), and the [original Agent-EDA project](https://github.com/boltzeda/agent_eda).
