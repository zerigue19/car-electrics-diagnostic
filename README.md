# car-electrics-diagnostic — car electrics diagnostic assistant

**Developer: Zeraig Amine** · Version 1.0.0 · License: MIT

A Python 3 tool (standard library only, no network) for 12 V car-electrics
calculations and ordered, measurement-based diagnostic checklists. All
reference values are generic approximate indicators for common 12 V systems,
not manufacturer specifications for any specific model — always check the
vehicle's service manual.

## Features

- **Voltage drop in a wire** — from current, length, cross-section and metal
  (copper: resistivity 0.0175 Ω·mm²/m, aluminium: 0.0282 Ω·mm²/m at ~20 °C),
  with an option to include the return conductor (`--round-trip`).
- **Parasitic drain while parked** — from drain current (mA) and battery
  capacity (Ah): daily consumption, daily discharge percentage, and an
  estimated number of days the battery lasts (by default, 50% of the capacity
  is treated as usable). Generic indicator: many modern cars settle below
  ~50 mA once the modules have gone to sleep.
- **12 V battery state of charge from resting voltage** — a documented
  approximate table for a rested, unloaded flooded lead-acid battery
  (12.73 V ≈ 100%, 12.50 V ≈ 80%, 12.11 V ≈ 50%), with linear interpolation
  between the points.
- **Ohm's law** — from any two of V/I/R/P.
- **Fuse sizing** — load current from power/voltage plus a safety margin
  (25% by default), selecting the next suitable standard fuse rating from a
  standard list.
- **Checklists** (7 steps each: what to measure, the expected value, and how
  to interpret the result): `no-crank` (engine does not crank), `charging`
  (charging/alternator problem), `parasitic-drain` (drain flattening the
  battery).
- **Report export** as text or JSON (`--format` / `--output`) for any
  calculator or checklist.
- **Tkinter interface** with simple tabs in `gui.py`; the CLI works fully
  without it.

## Usage

Requires only Python 3.9+, with no external packages.

```bash
# Voltage drop: 10 A in a 5 m copper wire with a 2.5 mm² cross-section
python3 car_electrics.py voltage-drop --current 10 --length 5 --area 2.5
# -> resistance_ohm: 0.035, voltage_drop_v: 0.35, power_loss_w: 3.5

# 200 mA drain on a 60 Ah battery
python3 car_electrics.py parasitic-drain --drain-ma 200 --capacity-ah 60
# -> consumption_ah_per_day: 4.8, estimated_days_to_usable_limit: 6.25

# Battery state of charge from resting voltage
python3 car_electrics.py battery-soc --voltage 12.37
# -> state_of_charge_percent: 70

# Ohm's law (any two values)
python3 car_electrics.py ohm --voltage 12 --resistance 4
# -> current_a: 3, power_w: 36

# Fuse for a 120 W load on 12 V, with a JSON report saved to a file
python3 car_electrics.py fuse --power 120 --voltage 12 --format json --output report.json
# -> load_current_a: 10, required_rating_a: 12.5, recommended_fuse_a: 15

# Checklists
python3 car_electrics.py checklist --list
python3 car_electrics.py checklist no-crank
python3 car_electrics.py checklist charging --format json --output charging.json

# Graphical interface (optional)
python3 gui.py
# or: python3 car_electrics.py gui
```

Invalid inputs (negative/zero values, an unknown metal, the wrong number of
values for Ohm's law, ...) are rejected with a clear error message and exit
code 2.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

27 tests: every calculator checked against hand-computed values, rejection of
invalid inputs, completeness of the three checklists, validity of the
JSON/text reports, and CLI exit codes.

## Structure

```
car_electrics.py          # calculators + checklists + reports + CLI
gui.py                    # Tkinter interface (tabs) — separate file
tests/test_car_electrics.py
README.md  LICENSE  .gitignore
```

## Honest limits

- The SoC values, resistivities, drain limit and voltage-drop limits are
  generic approximate indicators; temperature, battery age and type (AGM/gel)
  and smart-charging systems change the results.
- The endurance estimate ignores self-discharge, temperature and battery age,
  so the real duration is usually shorter.
- The fuse protects the wire: make sure the wire's current capacity is at
  least the fuse rating; the tool does not calculate the suitable wire
  cross-section.
- Tkinter interface: the voltage-drop tab is copper-only (aluminium is
  available in the CLI), and the Ohm's-law tab takes V and R (the other
  combinations are in the CLI).
