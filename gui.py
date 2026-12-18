#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tkinter interface for car-electrics-diagnostic.
Developer: Zeraig Amine

Run:  python3 gui.py
The CLI (car_electrics.py) works fully without this file / without Tkinter.
Importing this module does not open a window; the window is created only
by main().
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Dict, List, Tuple

import car_electrics as ce

# A field is (label, default_text). A calculator tab is built from a list of
# fields plus a function mapping the parsed floats to a result object.
Field = Tuple[str, str]


def _parse_fields(entries: Dict[str, tk.Entry]) -> Dict[str, float]:
    values: Dict[str, float] = {}
    for label, entry in entries.items():
        text = entry.get().strip().replace(",", ".")
        if not text:
            raise ValueError(f"Field '{label}' is empty.")
        try:
            values[label] = float(text)
        except ValueError:
            raise ValueError(f"Field '{label}' is not a number: {text!r}.") from None
    return values


class CalculatorTab(ttk.Frame):
    """Simple form: labelled numeric fields, a button, and a result box."""

    def __init__(
        self,
        parent: tk.Widget,
        fields: List[Field],
        compute: Callable[[Dict[str, float]], object],
        title: str,
    ) -> None:
        super().__init__(parent, padding=10)
        self._compute = compute
        self._title = title
        self._entries: Dict[str, tk.Entry] = {}

        for row, (label, default) in enumerate(fields):
            ttk.Label(self, text=label).grid(row=row, column=0, sticky="w", pady=2)
            entry = ttk.Entry(self, width=22)
            entry.insert(0, default)
            entry.grid(row=row, column=1, sticky="w", pady=2)
            self._entries[label] = entry

        button_row = len(fields)
        ttk.Button(self, text="Calculate / احسب", command=self._on_calculate).grid(
            row=button_row, column=0, columnspan=2, pady=8, sticky="w"
        )
        self._output = tk.Text(self, width=72, height=16, wrap="word")
        self._output.grid(row=button_row + 1, column=0, columnspan=2, sticky="nsew")
        self.rowconfigure(button_row + 1, weight=1)
        self.columnconfigure(1, weight=1)

    def _on_calculate(self) -> None:
        try:
            values = _parse_fields(self._entries)
            result = self._compute(values)
            text = ce.format_text_report(self._title, result)
        except ValueError as exc:
            messagebox.showerror("Input error / خطأ في الإدخال", str(exc))
            return
        self._output.delete("1.0", tk.END)
        self._output.insert(tk.END, text)


class ChecklistTab(ttk.Frame):
    def __init__(self, parent: tk.Widget) -> None:
        super().__init__(parent, padding=10)
        self._keys = sorted(ce.CHECKLISTS)
        ttk.Label(self, text="Checklist / قائمة فحص:").grid(row=0, column=0, sticky="w")
        self._choice = ttk.Combobox(
            self,
            state="readonly",
            width=52,
            values=[
                f"{key} — {ce.CHECKLISTS[key].title_en}" for key in self._keys
            ],
        )
        self._choice.current(0)
        self._choice.grid(row=0, column=1, sticky="w", padx=6)
        ttk.Button(self, text="Show / اعرض", command=self._on_show).grid(
            row=0, column=2, sticky="w"
        )
        self._output = tk.Text(self, width=88, height=26, wrap="word")
        self._output.grid(row=1, column=0, columnspan=3, sticky="nsew", pady=8)
        self.rowconfigure(1, weight=1)
        self.columnconfigure(1, weight=1)
        self._on_show()

    def _on_show(self) -> None:
        key = self._keys[self._choice.current()]
        text = ce.format_text_report(f"checklist:{key}", ce.get_checklist(key))
        self._output.delete("1.0", tk.END)
        self._output.insert(tk.END, text)


def build_app(root: tk.Tk) -> ttk.Notebook:
    root.title(f"{ce.TOOL_NAME} {ce.__version__} — Developer: {ce.DEVELOPER}")
    notebook = ttk.Notebook(root)

    notebook.add(
        CalculatorTab(
            notebook,
            [
                ("Current (A)", "10"),
                ("Length one-way (m)", "5"),
                ("Cross-section (mm²)", "2.5"),
                ("System voltage (V)", "12"),
            ],
            lambda v: ce.voltage_drop(
                current_a=v["Current (A)"],
                length_m=v["Length one-way (m)"],
                cross_section_mm2=v["Cross-section (mm²)"],
                metal="copper",
                system_voltage_v=v["System voltage (V)"],
            ),
            "voltage-drop (copper)",
        ),
        text="Voltage drop",
    )
    notebook.add(
        CalculatorTab(
            notebook,
            [
                ("Drain (mA)", "50"),
                ("Battery capacity (Ah)", "60"),
                ("Usable (%)", "50"),
            ],
            lambda v: ce.parasitic_drain(
                drain_ma=v["Drain (mA)"],
                battery_capacity_ah=v["Battery capacity (Ah)"],
                usable_percent=v["Usable (%)"],
            ),
            "parasitic-drain",
        ),
        text="Parasitic drain",
    )
    notebook.add(
        CalculatorTab(
            notebook,
            [("Resting voltage (V)", "12.50")],
            lambda v: ce.battery_soc(v["Resting voltage (V)"]),
            "battery-soc",
        ),
        text="Battery SoC",
    )
    notebook.add(
        CalculatorTab(
            notebook,
            [("Voltage (V)", "12"), ("Resistance (Ω)", "4")],
            lambda v: ce.ohms_law(
                voltage_v=v["Voltage (V)"], resistance_ohm=v["Resistance (Ω)"]
            ),
            "ohm",
        ),
        text="Ohm's law",
    )
    notebook.add(
        CalculatorTab(
            notebook,
            [
                ("Load power (W)", "120"),
                ("Voltage (V)", "12"),
                ("Margin (%)", "25"),
            ],
            lambda v: ce.fuse_size(
                load_power_w=v["Load power (W)"],
                voltage_v=v["Voltage (V)"],
                margin_percent=v["Margin (%)"],
            ),
            "fuse",
        ),
        text="Fuse",
    )
    notebook.add(ChecklistTab(notebook), text="Checklists")

    notebook.pack(fill="both", expand=True)
    ttk.Label(
        root,
        text=(
            f"Developer: {ce.DEVELOPER} — generic approximate indicators, "
            "not manufacturer specifications."
        ),
    ).pack(side="bottom", pady=4)
    return notebook


def main() -> None:
    root = tk.Tk()
    build_app(root)
    root.mainloop()


if __name__ == "__main__":
    main()
