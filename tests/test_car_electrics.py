#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit tests for car-electrics-diagnostic. Developer: Zeraig Amine

Run from the project root:
    python3 -m unittest discover -s tests -v

Expected values below are computed by hand from the documented formulas
and tables, not copied from the implementation's output.
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import car_electrics as ce  # noqa: E402


class VoltageDropTests(unittest.TestCase):
    def test_copper_hand_calculated(self):
        # R = 0.0175 * 5 / 2.5 = 0.035 ohm; drop = 10 * 0.035 = 0.35 V;
        # power = 10 * 0.35 = 3.5 W; percent = 0.35/12*100 = 2.9167 %
        r = ce.voltage_drop(10, 5, 2.5, metal="copper")
        self.assertAlmostEqual(r.resistance_ohm, 0.035, places=9)
        self.assertAlmostEqual(r.voltage_drop_v, 0.35, places=9)
        self.assertAlmostEqual(r.power_loss_w, 3.5, places=9)
        self.assertAlmostEqual(r.voltage_drop_percent, 2.9166667, places=6)
        self.assertAlmostEqual(r.voltage_at_load_v, 11.65, places=9)

    def test_aluminium_hand_calculated(self):
        # R = 0.0282 * 10 / 4 = 0.0705 ohm; drop = 20 * 0.0705 = 1.41 V
        r = ce.voltage_drop(20, 10, 4, metal="aluminium")
        self.assertAlmostEqual(r.resistance_ohm, 0.0705, places=9)
        self.assertAlmostEqual(r.voltage_drop_v, 1.41, places=9)

    def test_round_trip_doubles_conductor(self):
        # Round trip: conductor 2*5=10 m; R = 0.0175*10/2.5 = 0.07 ohm;
        # drop = 10 * 0.07 = 0.70 V
        r = ce.voltage_drop(10, 5, 2.5, round_trip=True)
        self.assertAlmostEqual(r.conductor_length_m, 10.0, places=9)
        self.assertAlmostEqual(r.voltage_drop_v, 0.70, places=9)

    def test_invalid_inputs_rejected(self):
        for kwargs in (
            dict(current_a=0, length_m=5, cross_section_mm2=2.5),
            dict(current_a=10, length_m=-1, cross_section_mm2=2.5),
            dict(current_a=10, length_m=5, cross_section_mm2=0),
            dict(current_a=10, length_m=5, cross_section_mm2=2.5, metal="iron"),
            dict(current_a=float("inf"), length_m=5, cross_section_mm2=2.5),
        ):
            with self.assertRaises(ValueError, msg=str(kwargs)):
                ce.voltage_drop(**kwargs)


class ParasiticDrainTests(unittest.TestCase):
    def test_hand_calculated(self):
        # 50 mA = 0.05 A -> 1.2 Ah/day; 60 Ah battery -> 2 %/day;
        # usable 50% = 30 Ah -> 30/1.2 = 25 days; full: 60/1.2 = 50 days
        r = ce.parasitic_drain(50, 60)
        self.assertAlmostEqual(r.consumption_ah_per_day, 1.2, places=9)
        self.assertAlmostEqual(r.discharge_percent_per_day, 2.0, places=9)
        self.assertAlmostEqual(r.estimated_days_to_usable_limit, 25.0, places=9)
        self.assertAlmostEqual(r.estimated_days_to_full_discharge, 50.0, places=9)

    def test_high_drain_hand_calculated(self):
        # 200 mA = 0.2 A -> 4.8 Ah/day; usable 30 Ah -> 6.25 days
        r = ce.parasitic_drain(200, 60)
        self.assertAlmostEqual(r.estimated_days_to_usable_limit, 6.25, places=9)
        self.assertIn("Above", r.assessment)

    def test_invalid_inputs_rejected(self):
        for args in ((0, 60), (-5, 60), (50, 0), (50, -60)):
            with self.assertRaises(ValueError, msg=str(args)):
                ce.parasitic_drain(*args)
        with self.assertRaises(ValueError):
            ce.parasitic_drain(50, 60, usable_percent=101)


class BatterySocTests(unittest.TestCase):
    def test_table_points(self):
        self.assertEqual(ce.battery_soc(12.73).state_of_charge_percent, 100.0)
        self.assertEqual(ce.battery_soc(12.50).state_of_charge_percent, 80.0)
        self.assertEqual(ce.battery_soc(12.11).state_of_charge_percent, 50.0)
        self.assertEqual(ce.battery_soc(11.31).state_of_charge_percent, 0.0)

    def test_interpolation_hand_calculated(self):
        # 12.56 V is halfway between 12.50 (80%) and 12.62 (90%) -> 85%
        self.assertEqual(ce.battery_soc(12.56).state_of_charge_percent, 85.0)

    def test_above_table_clamped_with_note(self):
        r = ce.battery_soc(13.2)
        self.assertEqual(r.state_of_charge_percent, 100.0)
        self.assertIn("surface charge", r.assessment)

    def test_invalid_inputs_rejected(self):
        for bad in (0, -12.5, 25.0, float("nan")):
            with self.assertRaises(ValueError, msg=str(bad)):
                ce.battery_soc(bad)


class OhmsLawTests(unittest.TestCase):
    def test_voltage_and_resistance(self):
        # V=12, R=4 -> I=3 A, P=36 W
        r = ce.ohms_law(voltage_v=12, resistance_ohm=4)
        self.assertAlmostEqual(r.current_a, 3.0, places=9)
        self.assertAlmostEqual(r.power_w, 36.0, places=9)

    def test_current_and_power(self):
        # I=2, P=48 -> V=24 V, R=12 ohm
        r = ce.ohms_law(current_a=2, power_w=48)
        self.assertAlmostEqual(r.voltage_v, 24.0, places=9)
        self.assertAlmostEqual(r.resistance_ohm, 12.0, places=9)

    def test_resistance_and_power(self):
        # R=9, P=36 -> I=sqrt(36/9)=2 A, V=18 V
        r = ce.ohms_law(resistance_ohm=9, power_w=36)
        self.assertAlmostEqual(r.current_a, 2.0, places=9)
        self.assertAlmostEqual(r.voltage_v, 18.0, places=9)

    def test_voltage_and_current(self):
        # V=14, I=2 -> R=7 ohm, P=28 W
        r = ce.ohms_law(voltage_v=14, current_a=2)
        self.assertAlmostEqual(r.resistance_ohm, 7.0, places=9)
        self.assertAlmostEqual(r.power_w, 28.0, places=9)

    def test_wrong_count_rejected(self):
        with self.assertRaises(ValueError):
            ce.ohms_law(voltage_v=12)
        with self.assertRaises(ValueError):
            ce.ohms_law(voltage_v=12, current_a=2, resistance_ohm=6)
        with self.assertRaises(ValueError):
            ce.ohms_law()

    def test_non_positive_rejected(self):
        with self.assertRaises(ValueError):
            ce.ohms_law(voltage_v=12, current_a=0)
        with self.assertRaises(ValueError):
            ce.ohms_law(voltage_v=-12, current_a=2)


class FuseTests(unittest.TestCase):
    def test_hand_calculated(self):
        # 120 W / 12 V = 10 A; +25% margin = 12.5 A -> next standard 15 A
        r = ce.fuse_size(120, 12)
        self.assertAlmostEqual(r.load_current_a, 10.0, places=9)
        self.assertAlmostEqual(r.required_rating_a, 12.5, places=9)
        self.assertEqual(r.recommended_fuse_a, 15.0)

    def test_small_load(self):
        # 60 W / 12 V = 5 A; +25% = 6.25 A -> 7.5 A
        r = ce.fuse_size(60, 12)
        self.assertEqual(r.recommended_fuse_a, 7.5)

    def test_zero_margin_exact_rating(self):
        # 120 W / 12 V = 10 A, no margin -> exactly the 10 A rating
        r = ce.fuse_size(120, 12, margin_percent=0)
        self.assertEqual(r.recommended_fuse_a, 10.0)

    def test_invalid_inputs_rejected(self):
        with self.assertRaises(ValueError):
            ce.fuse_size(0, 12)
        with self.assertRaises(ValueError):
            ce.fuse_size(120, 0)
        with self.assertRaises(ValueError):
            ce.fuse_size(120, 12, margin_percent=-5)
        # Far beyond the largest standard rating in the table (200 A)
        with self.assertRaises(ValueError):
            ce.fuse_size(100000, 12)


class ChecklistTests(unittest.TestCase):
    def test_three_checklists_exist_and_complete(self):
        self.assertEqual(
            sorted(ce.CHECKLISTS), ["charging", "no-crank", "parasitic-drain"]
        )
        for key, checklist in ce.CHECKLISTS.items():
            self.assertGreaterEqual(len(checklist.steps), 5, key)
            self.assertTrue(checklist.title_en.strip(), key)
            self.assertTrue(checklist.title_ar.strip(), key)
            self.assertTrue(checklist.safety.strip(), key)
            for expected_number, step in enumerate(checklist.steps, start=1):
                self.assertEqual(step.step, expected_number, key)
                self.assertTrue(step.measure.strip(), key)
                self.assertTrue(step.expected.strip(), key)
                self.assertTrue(step.interpretation.strip(), key)

    def test_unknown_checklist_rejected(self):
        with self.assertRaises(ValueError):
            ce.get_checklist("engine-misfire")


class ReportAndCliTests(unittest.TestCase):
    def test_json_report_is_valid_and_carries_credit(self):
        rendered = ce.format_json_report("fuse", ce.fuse_size(120, 12))
        data = json.loads(rendered)
        self.assertEqual(data["developer"], "Zeraig Amine")
        self.assertEqual(data["result"]["recommended_fuse_a"], 15.0)

    def test_text_report_contains_steps(self):
        rendered = ce.format_text_report(
            "checklist:no-crank", ce.get_checklist("no-crank")
        )
        self.assertIn("Zeraig Amine", rendered)
        self.assertIn("Step 1:", rendered)
        self.assertIn("Expected:", rendered)
        self.assertIn("Interpretation:", rendered)

    def test_bad_format_rejected(self):
        with self.assertRaises(ValueError):
            ce.emit_report("fuse", ce.fuse_size(120, 12), output_format="xml")

    def test_cli_success_and_error_exit_codes(self):
        self.assertEqual(
            ce.main(["voltage-drop", "--current", "10", "--length", "5",
                     "--area", "2.5"]),
            0,
        )
        self.assertEqual(ce.main(["checklist", "--list"]), 0)
        # Invalid value -> clean error exit code 2, no traceback
        self.assertEqual(
            ce.main(["voltage-drop", "--current", "-10", "--length", "5",
                     "--area", "2.5"]),
            2,
        )
        self.assertEqual(ce.main([]), 2)


if __name__ == "__main__":
    unittest.main()
