#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
car-electrics-diagnostic — مساعد تشخيص كهرباء سيارات
Developer: Zeraig Amine

Python 3 standard library only. No network access.

Calculators:
  * Voltage drop in a wire (copper / aluminium)
  * Parasitic (standby) current drain and battery endurance estimate
  * 12 V lead-acid battery state of charge from resting voltage
  * Ohm's law / power from any two of V, I, R, P
  * Fuse sizing from load power, voltage and a safety margin

Plus ordered, measurement-based checklists for:
  * no-crank, charging-system problems, parasitic drain

All reference values are generic, approximate indicators for typical
12 V passenger-car systems. They are NOT manufacturer specifications for
any specific model; always confirm against the vehicle's service manual.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

__version__ = "1.0.0"
DEVELOPER = "Zeraig Amine"
TOOL_NAME = "car-electrics-diagnostic"

# ---------------------------------------------------------------------------
# Reference data (documented, approximate)
# ---------------------------------------------------------------------------

# Electrical resistivity at ~20 °C, in ohm·mm²/m.
# Copper:    1.75e-8 ohm·m  -> 0.0175 ohm·mm²/m (commonly tabulated value
#            for annealed copper; pure copper is 1.68e-8 ohm·m).
# Aluminium: 2.82e-8 ohm·m  -> 0.0282 ohm·mm²/m (commonly tabulated value).
# Resistance rises with temperature (~+0.4 %/°C for both metals), so a hot
# wire drops more voltage than this 20 °C estimate.
RESISTIVITY_OHM_MM2_PER_M: Dict[str, float] = {
    "copper": 0.0175,
    "aluminium": 0.0282,
}
# Accept the US spelling as an alias.
RESISTIVITY_OHM_MM2_PER_M["aluminum"] = RESISTIVITY_OHM_MM2_PER_M["aluminium"]

# Approximate state of charge of a flooded 12 V lead-acid battery versus
# open-circuit (resting) voltage, measured after the surface charge has
# dissipated (several hours at rest, no load, ~20-25 °C). This is the
# widely published generic table; AGM/gel batteries read slightly higher
# and temperature shifts the values, so treat the result as an estimate.
# (voltage, state_of_charge_percent), descending.
BATTERY_SOC_TABLE: Tuple[Tuple[float, float], ...] = (
    (12.73, 100.0),
    (12.62, 90.0),
    (12.50, 80.0),
    (12.37, 70.0),
    (12.24, 60.0),
    (12.11, 50.0),
    (11.98, 40.0),
    (11.85, 30.0),
    (11.72, 20.0),
    (11.58, 10.0),
    (11.31, 0.0),
)

# Common standard automotive blade-fuse ratings (amperes), ascending.
STANDARD_FUSE_RATINGS_A: Tuple[float, ...] = (
    1.0, 2.0, 3.0, 4.0, 5.0, 7.5, 10.0, 15.0, 20.0, 25.0, 30.0,
    35.0, 40.0, 50.0, 60.0, 70.0, 80.0, 100.0, 125.0, 150.0, 200.0,
)

# Generic indicator only: many modern cars settle below ~50 mA after all
# modules sleep; older/simple cars are often well below that. The correct
# limit is model-specific — this is a rough orientation value, not a spec.
TYPICAL_PARASITIC_LIMIT_MA = 50.0


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def _require_positive(name: str, value: float) -> float:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {value!r}.")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value!r}.")
    if value <= 0:
        raise ValueError(f"{name} must be greater than 0, got {value}.")
    return value


def _require_non_negative(name: str, value: float) -> float:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {value!r}.")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value!r}.")
    if value < 0:
        raise ValueError(f"{name} must not be negative, got {value}.")
    return value


# ---------------------------------------------------------------------------
# Calculators
# ---------------------------------------------------------------------------

@dataclass
class VoltageDropResult:
    metal: str
    resistivity_ohm_mm2_per_m: float
    current_a: float
    conductor_length_m: float
    cross_section_mm2: float
    resistance_ohm: float
    voltage_drop_v: float
    power_loss_w: float
    system_voltage_v: float
    voltage_drop_percent: float
    voltage_at_load_v: float
    assessment: str


def voltage_drop(
    current_a: float,
    length_m: float,
    cross_section_mm2: float,
    metal: str = "copper",
    system_voltage_v: float = 12.0,
    round_trip: bool = False,
) -> VoltageDropResult:
    """Voltage drop in a wire: R = rho * L / A, drop = I * R.

    ``length_m`` is the one-way length of the run. With ``round_trip=True``
    the return conductor is included as well (total conductor = 2 * length),
    which is the right model when the return path is a wire of the same
    size rather than the vehicle body.
    """
    current_a = _require_positive("current_a", current_a)
    length_m = _require_positive("length_m", length_m)
    cross_section_mm2 = _require_positive("cross_section_mm2", cross_section_mm2)
    system_voltage_v = _require_positive("system_voltage_v", system_voltage_v)
    if not isinstance(metal, str) or metal.strip().lower() not in RESISTIVITY_OHM_MM2_PER_M:
        raise ValueError(
            "metal must be 'copper' or 'aluminium', got "
            f"{metal!r}."
        )
    metal_key = metal.strip().lower()
    if metal_key == "aluminum":
        metal_key = "aluminium"
    rho = RESISTIVITY_OHM_MM2_PER_M[metal_key]

    conductor_length = length_m * 2.0 if round_trip else length_m
    resistance = rho * conductor_length / cross_section_mm2
    drop = current_a * resistance
    percent = drop / system_voltage_v * 100.0

    # Generic orientation only (common workshop rule of thumb): keep the
    # total drop in a feed+ground path small; >~3% deserves attention and
    # >~5% is usually a real problem for most 12 V loads. Starter main
    # cables are judged by absolute drop under cranking instead.
    if percent <= 3.0:
        assessment = "OK (<= 3% of system voltage; generic indicator)"
    elif percent <= 5.0:
        assessment = "Borderline (3-5% of system voltage; generic indicator)"
    else:
        assessment = "High (> 5% of system voltage; consider a larger cross-section)"

    return VoltageDropResult(
        metal=metal_key,
        resistivity_ohm_mm2_per_m=rho,
        current_a=current_a,
        conductor_length_m=conductor_length,
        cross_section_mm2=cross_section_mm2,
        resistance_ohm=resistance,
        voltage_drop_v=drop,
        power_loss_w=current_a * drop,
        system_voltage_v=system_voltage_v,
        voltage_drop_percent=percent,
        voltage_at_load_v=system_voltage_v - drop,
        assessment=assessment,
    )


@dataclass
class ParasiticDrainResult:
    drain_ma: float
    drain_a: float
    battery_capacity_ah: float
    usable_percent: float
    usable_capacity_ah: float
    consumption_ah_per_day: float
    discharge_percent_per_day: float
    estimated_days_to_usable_limit: float
    estimated_days_to_full_discharge: float
    assessment: str


def parasitic_drain(
    drain_ma: float,
    battery_capacity_ah: float,
    usable_percent: float = 50.0,
) -> ParasiticDrainResult:
    """Estimate how long a battery survives a standby (parasitic) drain.

    ``usable_percent`` is the share of nominal capacity you are willing to
    spend before the battery is considered too flat to rely on for
    starting (default 50%: a lead-acid battery that is repeatedly taken
    far below half charge ages quickly and may not crank the engine).
    The estimate ignores self-discharge, temperature and battery age, so
    real endurance is usually shorter.
    """
    drain_ma = _require_positive("drain_ma", drain_ma)
    battery_capacity_ah = _require_positive("battery_capacity_ah", battery_capacity_ah)
    usable_percent = _require_positive("usable_percent", usable_percent)
    if usable_percent > 100.0:
        raise ValueError(f"usable_percent must be at most 100, got {usable_percent}.")

    drain_a = drain_ma / 1000.0
    per_day_ah = drain_a * 24.0
    usable_ah = battery_capacity_ah * usable_percent / 100.0

    if drain_ma <= TYPICAL_PARASITIC_LIMIT_MA:
        assessment = (
            f"Within the generic ~{TYPICAL_PARASITIC_LIMIT_MA:.0f} mA indicator "
            "for many modern cars after modules sleep (model-specific limits differ)"
        )
    else:
        assessment = (
            f"Above the generic ~{TYPICAL_PARASITIC_LIMIT_MA:.0f} mA indicator — "
            "worth investigating (confirm the model-specific limit in the manual)"
        )

    return ParasiticDrainResult(
        drain_ma=drain_ma,
        drain_a=drain_a,
        battery_capacity_ah=battery_capacity_ah,
        usable_percent=usable_percent,
        usable_capacity_ah=usable_ah,
        consumption_ah_per_day=per_day_ah,
        discharge_percent_per_day=per_day_ah / battery_capacity_ah * 100.0,
        estimated_days_to_usable_limit=usable_ah / per_day_ah,
        estimated_days_to_full_discharge=battery_capacity_ah / per_day_ah,
        assessment=assessment,
    )


@dataclass
class BatterySocResult:
    resting_voltage_v: float
    state_of_charge_percent: float
    assessment: str
    note: str


def battery_soc(resting_voltage_v: float) -> BatterySocResult:
    """Approximate state of charge of a 12 V lead-acid battery.

    Linear interpolation on BATTERY_SOC_TABLE (flooded battery, rested,
    no load, ~20-25 °C). Values above the table are reported as 100% with
    a surface-charge/charging note; values below it as 0%.
    """
    resting_voltage_v = _require_positive("resting_voltage_v", resting_voltage_v)
    if resting_voltage_v > 20.0:
        raise ValueError(
            f"resting_voltage_v={resting_voltage_v} is implausible for a 12 V "
            "battery; check the measurement and the meter range."
        )

    note = (
        "Approximate generic table for a flooded 12 V lead-acid battery at "
        "rest (no load, surface charge dissipated, ~20-25 °C). AGM/gel read "
        "slightly higher; temperature and age shift the result."
    )
    top_v, top_soc = BATTERY_SOC_TABLE[0]
    bottom_v, bottom_soc = BATTERY_SOC_TABLE[-1]

    if resting_voltage_v >= top_v:
        soc = top_soc
        if resting_voltage_v > 12.9:
            assessment = (
                "At/above full-charge voltage — if measured right after "
                "driving or charging this may be surface charge; let it rest "
                "for several hours (or apply a brief small load) and re-measure"
            )
        else:
            assessment = "Fully charged (approx.)"
    elif resting_voltage_v <= bottom_v:
        soc = bottom_soc
        assessment = "Effectively discharged — charge promptly and test the battery"
    else:
        soc = bottom_soc
        for (v_hi, soc_hi), (v_lo, soc_lo) in zip(
            BATTERY_SOC_TABLE, BATTERY_SOC_TABLE[1:]
        ):
            if v_lo <= resting_voltage_v <= v_hi:
                fraction = (resting_voltage_v - v_lo) / (v_hi - v_lo)
                soc = soc_lo + fraction * (soc_hi - soc_lo)
                break
        if soc >= 75.0:
            assessment = "Well charged (approx.)"
        elif soc >= 50.0:
            assessment = "Partially discharged — charge before relying on it"
        elif soc >= 25.0:
            assessment = "Low — charge promptly; repeated deep discharge shortens battery life"
        else:
            assessment = "Very low — charge promptly and test the battery"

    return BatterySocResult(
        resting_voltage_v=resting_voltage_v,
        state_of_charge_percent=round(soc, 1),
        assessment=assessment,
        note=note,
    )


@dataclass
class OhmResult:
    voltage_v: float
    current_a: float
    resistance_ohm: float
    power_w: float


def ohms_law(
    voltage_v: Optional[float] = None,
    current_a: Optional[float] = None,
    resistance_ohm: Optional[float] = None,
    power_w: Optional[float] = None,
) -> OhmResult:
    """Solve V = I·R and P = V·I from exactly two of V, I, R, P."""
    given = {
        "voltage_v": voltage_v,
        "current_a": current_a,
        "resistance_ohm": resistance_ohm,
        "power_w": power_w,
    }
    provided = {k: v for k, v in given.items() if v is not None}
    if len(provided) != 2:
        raise ValueError(
            "Exactly two of voltage_v, current_a, resistance_ohm, power_w "
            f"must be given; got {len(provided)} ({sorted(provided)})."
        )
    values = {k: _require_positive(k, v) for k, v in provided.items()}
    v = values.get("voltage_v")
    i = values.get("current_a")
    r = values.get("resistance_ohm")
    p = values.get("power_w")

    if v is not None and i is not None:
        r = v / i
        p = v * i
    elif v is not None and r is not None:
        i = v / r
        p = v * i
    elif v is not None and p is not None:
        i = p / v
        r = v / i
    elif i is not None and r is not None:
        v = i * r
        p = v * i
    elif i is not None and p is not None:
        v = p / i
        r = v / i
    elif r is not None and p is not None:
        # P = I^2 * R  ->  I = sqrt(P / R); V = I * R
        i = math.sqrt(p / r)
        v = i * r
    else:  # pragma: no cover - guarded by the exactly-two check above
        raise ValueError("Unsupported combination of inputs.")

    return OhmResult(voltage_v=v, current_a=i, resistance_ohm=r, power_w=p)


@dataclass
class FuseResult:
    load_power_w: float
    voltage_v: float
    load_current_a: float
    margin_percent: float
    required_rating_a: float
    recommended_fuse_a: float
    note: str


def fuse_size(
    load_power_w: float,
    voltage_v: float = 12.0,
    margin_percent: float = 25.0,
) -> FuseResult:
    """Pick the next standard fuse rating above load current + margin.

    Load current I = P / V. The margin (default 25%, a common rule of
    thumb so the fuse does not run continuously near its rating) is added,
    then the smallest standard rating that is >= the required value is
    chosen. The fuse protects the *wire*: the chosen rating must also be
    at or below the ampacity of the wiring it protects — verify that
    separately; never fit a larger fuse to stop nuisance blowing.
    """
    load_power_w = _require_positive("load_power_w", load_power_w)
    voltage_v = _require_positive("voltage_v", voltage_v)
    margin_percent = _require_non_negative("margin_percent", margin_percent)
    if margin_percent > 200.0:
        raise ValueError(f"margin_percent must be at most 200, got {margin_percent}.")

    load_current = load_power_w / voltage_v
    required = load_current * (1.0 + margin_percent / 100.0)
    recommended = next(
        (rating for rating in STANDARD_FUSE_RATINGS_A if rating >= required), None
    )
    if recommended is None:
        raise ValueError(
            f"Required rating {required:.1f} A exceeds the largest standard "
            f"rating in the table ({STANDARD_FUSE_RATINGS_A[-1]:.0f} A); "
            "split the load or use a properly engineered high-current fuse."
        )
    return FuseResult(
        load_power_w=load_power_w,
        voltage_v=voltage_v,
        load_current_a=load_current,
        margin_percent=margin_percent,
        required_rating_a=required,
        recommended_fuse_a=recommended,
        note=(
            "The fuse protects the wire: confirm the wiring ampacity is at "
            "least the fuse rating. For inductive/motor loads check the "
            "inrush behaviour and the manufacturer's specification."
        ),
    )


# ---------------------------------------------------------------------------
# Checklists
# ---------------------------------------------------------------------------

@dataclass
class ChecklistStep:
    step: int
    measure: str
    expected: str
    interpretation: str


@dataclass
class Checklist:
    key: str
    title_en: str
    title_ar: str
    safety: str
    steps: List[ChecklistStep]


_SAFETY_COMMON = (
    "Safety: work with the gearbox in Park/Neutral and the handbrake on; "
    "keep hands, clothing and test leads away from belts and fans (an "
    "electric fan can start unexpectedly); never short the battery; "
    "disconnect the negative terminal first when removing it. Values below "
    "are generic indicators for typical 12 V cars, not model specifications."
)

CHECKLISTS: Dict[str, Checklist] = {
    "no-crank": Checklist(
        key="no-crank",
        title_en="Engine does not crank (no-crank / starter does not turn)",
        title_ar="المحرك لا يدور (لا يوجد دوران من بادئ التشغيل)",
        safety=_SAFETY_COMMON,
        steps=[
            ChecklistStep(
                1,
                "Battery resting voltage at the posts (engine off, rested, "
                "no load; measure on the posts, not only on the clamps).",
                "About 12.4-12.7 V for a reasonably charged battery; "
                "12.2 V is roughly half charged.",
                "Below ~12.2 V: charge and test the battery first — most "
                "no-crank cases start here. A good resting voltage does "
                "not prove the battery can deliver cranking current.",
            ),
            ChecklistStep(
                2,
                "Battery voltage at the posts while a helper turns the key "
                "to START (cranking/load test).",
                "Typically stays above ~9.6 V during cranking on a healthy "
                "12 V system.",
                "Drops far below ~9.6 V with a charged battery: weak "
                "battery (high internal resistance) or excessive starter "
                "draw. No drop at all and no crank: the starter is not "
                "being commanded or not receiving power — continue below.",
            ),
            ChecklistStep(
                3,
                "Voltage at the starter solenoid trigger terminal (small "
                "terminal) while the key is held at START, meter negative "
                "on the battery negative post.",
                "Close to battery voltage (roughly 12 V, a little less "
                "under load).",
                "No/low trigger voltage: fault is upstream — ignition "
                "switch, starter relay, neutral/clutch safety switch, "
                "immobilizer, or wiring. Full trigger voltage but no "
                "crank: fault is at the starter/solenoid or its main "
                "power/ground path.",
            ),
            ChecklistStep(
                4,
                "Voltage at the starter main terminal (thick cable) "
                "relative to the battery negative post, at rest and "
                "during a start attempt.",
                "Essentially battery voltage at rest; during cranking it "
                "should track the battery-post voltage closely.",
                "Much lower than the battery post during the attempt: "
                "voltage drop in the positive cable or its connections "
                "(corrosion, loose or damaged cable).",
            ),
            ChecklistStep(
                5,
                "Voltage drop of the positive path under load: meter "
                "between battery positive post and starter main terminal "
                "during a start attempt.",
                "Small — ideally under ~0.2-0.3 V for this path under "
                "cranking load (generic indicator).",
                "Higher drop localizes resistance in the positive cable/"
                "terminals. Clean, tighten or replace as needed; re-test "
                "under load, not only visually.",
            ),
            ChecklistStep(
                6,
                "Voltage drop of the ground path under load: meter "
                "between battery negative post and a clean point on the "
                "engine block/starter body during a start attempt.",
                "Small — ideally under ~0.2-0.3 V under cranking load "
                "(generic indicator).",
                "Higher drop: faulty engine/body ground strap or its "
                "connections. A ground fault mimics a weak battery and a "
                "weak starter.",
            ),
            ChecklistStep(
                7,
                "If trigger, main feed and ground are all good: listen/"
                "feel for the solenoid click and, if equipped, measure "
                "starter current draw with a DC clamp meter during the "
                "attempt.",
                "A solid click with heavy current but no rotation points "
                "to the starter motor or a mechanically locked engine; "
                "click with near-zero current points to solenoid "
                "contacts/motor brushes.",
                "Do not keep cranking a locked engine. If the engine "
                "cannot be turned by hand (with the correct procedure), "
                "the problem is mechanical, not electrical.",
            ),
        ],
    ),
    "charging": Checklist(
        key="charging",
        title_en="Charging-system problem (battery goes flat / charge warning)",
        title_ar="مشكلة شحن / مولّد (البطارية تفرغ أو لمبة الشحن مضيئة)",
        safety=_SAFETY_COMMON,
        steps=[
            ChecklistStep(
                1,
                "Battery resting voltage at the posts, engine off and "
                "rested (no load).",
                "About 12.4-12.7 V if reasonably charged.",
                "Low resting voltage only proves the battery is "
                "discharged, not why. Charge it externally before judging "
                "the alternator, otherwise every later reading is skewed.",
            ),
            ChecklistStep(
                2,
                "Battery voltage at the posts with the engine idling, "
                "all electrical loads off.",
                "Typically about 13.8-14.7 V on a conventional 12 V "
                "system (smart-charging systems vary the target and may "
                "sit lower at times — check the manual).",
                "Stays at resting voltage or falls: the alternator is not "
                "charging (drive belt, excitation/control, wiring, fuse/"
                "fusible link, or the alternator itself). Far above "
                "~15 V: regulator/control fault — overcharging damages "
                "the battery and electronics; stop and repair.",
            ),
            ChecklistStep(
                3,
                "Same measurement at ~2000 rpm with heavy loads on "
                "(headlights, blower, heated rear window).",
                "Voltage holds roughly in the charging range above; a "
                "small dip at idle with full load can be normal, "
                "recovery with rpm is expected.",
                "Collapses under load: weak alternator output, slipping "
                "belt, or high resistance in the charge/ground path. "
                "Check belt condition and tension first — it is the "
                "cheapest cause.",
            ),
            ChecklistStep(
                4,
                "Voltage drop, alternator output terminal (B+) to "
                "battery positive post, engine running with loads on.",
                "Small — ideally under ~0.2-0.3 V (generic indicator).",
                "Higher drop: resistance in the charge cable, its "
                "terminals, or a partially failed fusible link. The "
                "alternator may be fine while the battery starves.",
            ),
            ChecklistStep(
                5,
                "Voltage drop, alternator casing/engine block to battery "
                "negative post, engine running with loads on.",
                "Small — ideally under ~0.2-0.3 V (generic indicator).",
                "Higher drop: ground strap/connection fault. Charging "
                "and cranking share this path, so both may suffer.",
            ),
            ChecklistStep(
                6,
                "AC ripple at the battery posts with the engine running "
                "(multimeter on AC volts, or an oscilloscope if "
                "available).",
                "Low — commonly under ~0.5 V AC, typically much less on a "
                "healthy alternator (generic indicator).",
                "High ripple suggests a failed rectifier diode or stator "
                "fault; it also causes poor charging and electrical "
                "noise. Confirm with a scope/load test before replacing.",
            ),
            ChecklistStep(
                7,
                "Warning-lamp/excitation and control wiring: charge "
                "warning lamp behaviour at key-on/engine-off and after "
                "start; on ECU-controlled alternators, check for fault "
                "codes and the control signal per the manual.",
                "Lamp on at key-on, off after start (conventional "
                "systems). ECU-controlled systems need model-specific "
                "data — do not guess pin values.",
                "No lamp at key-on can mean no excitation on some "
                "systems. Stored codes pointing at the alternator "
                "control circuit should be diagnosed before parts are "
                "replaced.",
            ),
        ],
    ),
    "parasitic-drain": Checklist(
        key="parasitic-drain",
        title_en="Parasitic drain flattening the battery while parked",
        title_ar="تسرب تيار يفرّغ البطارية أثناء الوقوف",
        safety=_SAFETY_COMMON,
        steps=[
            ChecklistStep(
                1,
                "Confirm the complaint: charge and test the battery, "
                "note resting voltage, leave the car parked as usual, "
                "re-measure after the usual parking period.",
                "A healthy charged battery loses little voltage over a "
                "few days; a steady fall confirms discharge while parked "
                "(or a self-discharging/failed battery).",
                "Rule out a weak battery first — a failing battery looks "
                "exactly like a parasitic drain.",
            ),
            ChecklistStep(
                2,
                "Prepare for current measurement: everything off, doors "
                "closed/latched, key away from the car, and wait for the "
                "modules to sleep (often ~20-45 minutes; model-specific).",
                "Current falls in steps as modules sleep, then stabilises.",
                "Measuring too early reads normal wake current and sends "
                "you chasing a fault that is not there. Opening a door "
                "or using the remote wakes the car and restarts the wait.",
            ),
            ChecklistStep(
                3,
                "Series current at the battery negative: ammeter (or DC "
                "clamp with mA resolution) between the negative post and "
                "the removed negative cable. Start on a high range.",
                "Generic indicator: many modern cars settle below "
                "~50 mA, often 20-50 mA; the model specification in the "
                "manual is what counts.",
                "Well above the limit after sleep = a real drain. Never "
                "crank or switch on heavy loads with a series ammeter "
                "connected — it will blow the meter fuse or worse.",
            ),
            ChecklistStep(
                4,
                "Estimate endurance from the measured drain (use the "
                "parasitic-drain calculator: drain mA + battery Ah).",
                "Compare estimated days with how long the car actually "
                "survives parked.",
                "If the estimate matches the complaint, the drain "
                "explains it. If the car dies much faster than the "
                "estimate, suspect the battery itself or an intermittent "
                "drain that was asleep during your test.",
            ),
            ChecklistStep(
                5,
                "Localise the circuit: with the ammeter still connected "
                "and the car asleep, pull fuses one at a time (note "
                "each position) and watch for the current to drop; "
                "refit each fuse before moving on.",
                "One fuse (or a small group) accounts for most of the "
                "excess current.",
                "Pulling a fuse can wake modules and spike the reading — "
                "wait for it to settle again. Alternative: measure the "
                "millivolt drop across each fuse and convert with the "
                "fuse manufacturer's chart, which avoids waking the car.",
            ),
            ChecklistStep(
                6,
                "On the identified circuit, disconnect its loads one at "
                "a time (module, lamp, aftermarket accessory, relay) "
                "while watching the current.",
                "Disconnecting the culprit drops the drain to the normal "
                "sleep level.",
                "Common culprits: stuck relay, glovebox/boot lamp staying "
                "on, faulty module not sleeping, aftermarket alarm/"
                "stereo/tracker wiring. Check for water ingress and "
                "chafed wiring on that circuit.",
            ),
            ChecklistStep(
                7,
                "Repair, then repeat the full sleep-current measurement "
                "from step 2 to verify, and re-check resting voltage "
                "after a normal parking period.",
                "Sleep current within the model limit and resting voltage "
                "stable over days.",
                "Verification matters: intermittent drains return. If "
                "the drain is gone but the battery still falls, the "
                "battery was damaged by repeated deep discharge — test "
                "and replace if needed.",
            ),
        ],
    ),
}


def get_checklist(key: str) -> Checklist:
    if not isinstance(key, str) or key not in CHECKLISTS:
        raise ValueError(
            f"Unknown checklist {key!r}. Available: {sorted(CHECKLISTS)}."
        )
    return CHECKLISTS[key]


# ---------------------------------------------------------------------------
# Report formatting / export
# ---------------------------------------------------------------------------

def result_to_dict(title: str, payload: Any) -> Dict[str, Any]:
    if hasattr(payload, "__dataclass_fields__"):
        data = asdict(payload)
    elif isinstance(payload, dict):
        data = payload
    else:
        raise ValueError(f"Unsupported report payload type: {type(payload).__name__}")
    return {
        "tool": TOOL_NAME,
        "version": __version__,
        "developer": DEVELOPER,
        "report": title,
        "result": data,
    }


def format_text_report(title: str, payload: Any) -> str:
    report = result_to_dict(title, payload)
    lines = [
        f"{TOOL_NAME} {__version__} — Developer: {DEVELOPER}",
        f"Report: {title}",
        "-" * 60,
    ]
    result = report["result"]
    if "steps" in result:  # a checklist
        lines.append(f"{result['title_en']}")
        lines.append(f"{result['title_ar']}")
        lines.append("")
        lines.append(result["safety"])
        for step in result["steps"]:
            lines.append("")
            lines.append(f"Step {step['step']}: {step['measure']}")
            lines.append(f"  Expected: {step['expected']}")
            lines.append(f"  Interpretation: {step['interpretation']}")
    else:
        for key, value in result.items():
            if isinstance(value, float):
                lines.append(f"{key}: {value:.6g}")
            else:
                lines.append(f"{key}: {value}")
    lines.append("-" * 60)
    lines.append(
        "Note: generic approximate indicators for typical 12 V cars, "
        "not manufacturer specifications."
    )
    return "\n".join(lines) + "\n"


def format_json_report(title: str, payload: Any) -> str:
    return json.dumps(result_to_dict(title, payload), ensure_ascii=False, indent=2) + "\n"


def emit_report(
    title: str,
    payload: Any,
    output_format: str = "text",
    output_path: Optional[str] = None,
) -> str:
    """Render a report as text or JSON; optionally also write it to a file."""
    if output_format not in ("text", "json"):
        raise ValueError(f"format must be 'text' or 'json', got {output_format!r}.")
    rendered = (
        format_json_report(title, payload)
        if output_format == "json"
        else format_text_report(title, payload)
    )
    if output_path:
        Path(output_path).write_text(rendered, encoding="utf-8")
    return rendered


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _add_report_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--format", choices=("text", "json"), default="text",
        help="Report format (default: text).",
    )
    parser.add_argument(
        "--output", metavar="PATH", default=None,
        help="Also write the report to this file (UTF-8).",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=TOOL_NAME,
        description=(
            f"{TOOL_NAME} {__version__} — car electrics diagnostic assistant "
            f"(مساعد تشخيص كهرباء سيارات). Developer: {DEVELOPER}. "
            "Standard library only, no network. Reference values are generic "
            "approximate indicators, not manufacturer specifications."
        ),
    )
    parser.add_argument("--version", action="version",
                        version=f"{TOOL_NAME} {__version__} — Developer: {DEVELOPER}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = sub.add_parser("voltage-drop", help="Voltage drop in a wire (copper/aluminium).")
    p.add_argument("--current", type=float, required=True, help="Current in amperes.")
    p.add_argument("--length", type=float, required=True,
                   help="One-way wire length in metres.")
    p.add_argument("--area", type=float, required=True,
                   help="Conductor cross-section in mm².")
    p.add_argument("--metal", choices=("copper", "aluminium", "aluminum"),
                   default="copper", help="Conductor metal (default: copper).")
    p.add_argument("--system-voltage", type=float, default=12.0,
                   help="System voltage in volts (default: 12).")
    p.add_argument("--round-trip", action="store_true",
                   help="Include the return conductor (total length = 2 x length).")
    _add_report_options(p)

    p = sub.add_parser("parasitic-drain",
                       help="Standby drain vs battery capacity / days estimate.")
    p.add_argument("--drain-ma", type=float, required=True,
                   help="Measured standby current in milliamperes.")
    p.add_argument("--capacity-ah", type=float, required=True,
                   help="Battery nominal capacity in ampere-hours.")
    p.add_argument("--usable-percent", type=float, default=50.0,
                   help="Usable share of capacity in %% (default: 50).")
    _add_report_options(p)

    p = sub.add_parser("battery-soc",
                       help="12 V battery state of charge from resting voltage.")
    p.add_argument("--voltage", type=float, required=True,
                   help="Resting (open-circuit) voltage in volts.")
    _add_report_options(p)

    p = sub.add_parser("ohm", help="Ohm's law: give exactly two of V, I, R, P.")
    p.add_argument("--voltage", type=float, default=None, help="Voltage in volts.")
    p.add_argument("--current", type=float, default=None, help="Current in amperes.")
    p.add_argument("--resistance", type=float, default=None, help="Resistance in ohms.")
    p.add_argument("--power", type=float, default=None, help="Power in watts.")
    _add_report_options(p)

    p = sub.add_parser("fuse", help="Fuse sizing from load power and voltage.")
    p.add_argument("--power", type=float, required=True, help="Load power in watts.")
    p.add_argument("--voltage", type=float, default=12.0,
                   help="Supply voltage in volts (default: 12).")
    p.add_argument("--margin-percent", type=float, default=25.0,
                   help="Safety margin in %% (default: 25).")
    _add_report_options(p)

    p = sub.add_parser("checklist", help="Ordered measurement checklist.")
    p.add_argument("name", nargs="?", choices=sorted(CHECKLISTS),
                   help="Which checklist to print.")
    p.add_argument("--list", action="store_true", help="List available checklists.")
    _add_report_options(p)

    sub.add_parser("gui", help="Launch the Tkinter graphical interface (gui.py).")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2

    try:
        if args.command == "voltage-drop":
            payload: Any = voltage_drop(
                current_a=args.current, length_m=args.length,
                cross_section_mm2=args.area, metal=args.metal,
                system_voltage_v=args.system_voltage,
                round_trip=args.round_trip,
            )
            title = "voltage-drop"
        elif args.command == "parasitic-drain":
            payload = parasitic_drain(
                drain_ma=args.drain_ma, battery_capacity_ah=args.capacity_ah,
                usable_percent=args.usable_percent,
            )
            title = "parasitic-drain"
        elif args.command == "battery-soc":
            payload = battery_soc(args.voltage)
            title = "battery-soc"
        elif args.command == "ohm":
            payload = ohms_law(
                voltage_v=args.voltage, current_a=args.current,
                resistance_ohm=args.resistance, power_w=args.power,
            )
            title = "ohm"
        elif args.command == "fuse":
            payload = fuse_size(
                load_power_w=args.power, voltage_v=args.voltage,
                margin_percent=args.margin_percent,
            )
            title = "fuse"
        elif args.command == "checklist":
            if args.list or not args.name:
                listing = {
                    "checklists": [
                        {"key": c.key, "title_en": c.title_en, "title_ar": c.title_ar,
                         "steps": len(c.steps)}
                        for c in CHECKLISTS.values()
                    ]
                }
                print(emit_report("checklist-list", listing,
                                  args.format, args.output), end="")
                return 0
            payload = get_checklist(args.name)
            title = f"checklist:{args.name}"
        elif args.command == "gui":
            # Imported lazily so the CLI works on machines without Tkinter.
            import gui  # noqa: PLC0415  (local module next to this file)

            gui.main()
            return 0
        else:  # pragma: no cover - argparse restricts the choices
            parser.print_help()
            return 2
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Error: could not write report: {exc}", file=sys.stderr)
        return 2

    try:
        rendered = emit_report(title, payload, args.format, args.output)
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(rendered, end="")
    if args.output:
        print(f"Report written to: {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
