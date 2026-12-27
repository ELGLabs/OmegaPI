# SPDX-License-Identifier: GPL-2.0-only
"""Onion CLI and Python GPIO operations on private simulated files."""

import contextlib
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import omega


class GpioCompatibility(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for name in ("GPIO", "RUN", "PROFILES", "MUX", "ONEWIRE"):
            stack.enter_context(patch.object(omega, name, self.root / name))
        omega.RUN.mkdir()
        omega.GPIO.mkdir()
        stack.enter_context(patch.object(omega, "check_bank"))
        stack.enter_context(patch.object(omega.os, "geteuid", return_value=0))
        with patch.dict(sys.modules, omegapi_hw=omega):
            self.module = importlib.import_module("onionGpio")
        self.pin = self.module.OnionGpio(gpio=2, verbose=0)
        self.directory = omega.GPIO / "gpio2"

    def export(self):
        self.directory.mkdir()
        (self.directory / "direction").write_text("in")
        (self.directory / "active_low").write_text("0")
        (self.directory / "value").write_text("1")
        (omega.RUN / "pin-2").touch()

    def invoke(self, *args):
        result = io.StringIO()
        with contextlib.redirect_stdout(result):
            action = omega.arguments("fast-gpio", list(args))
            action.func(action)
        return result.getvalue().strip()

    def test_polarity_before_and_after_direction(self):
        self.assertEqual(self.pin.getActiveLow(), 0)
        self.assertFalse(self.directory.exists())
        self.export()
        self.assertEqual(self.pin.setActiveLow(), 0)
        self.assertEqual(self.pin.getActiveLow(), 1)
        self.assertEqual(self.pin.setOutputDirection(initial=1), 0)
        self.assertEqual(omega.read(self.directory / "direction"), "low")
        self.assertEqual(self.pin.setValue(0), 0)
        self.assertEqual(omega.read(self.directory / "direction"), "high")
        self.assertEqual(self.pin.setActiveHigh(), 0)
        self.assertEqual(self.pin.setOutputDirection(defaultValue=0), 0)
        self.assertEqual(omega.read(self.directory / "direction"), "low")
        self.assertEqual(self.pin.setOutputDirection(initial=2), -1)
        self.assertEqual(self.pin.setOutputDirection(True), -1)
        self.assertEqual(self.pin.gpio, self.pin.gpioNumber)
        with self.assertRaises(ValueError):
            self.module.OnionGpio(2, gpio=3)

    def test_polarity_never_takes_another_line_or_stops_pwm(self):
        self.export()
        marker = omega.RUN / "soft-pwm-2"
        marker.touch()
        self.assertEqual(self.pin.setActiveLow(), -1)
        self.assertTrue(marker.exists())
        marker.unlink()
        (omega.RUN / "pin-2").unlink()
        self.assertEqual(self.pin.setActiveLow(), -1)
        self.assertEqual(self.pin.getActiveLow(), 0)

    def test_fast_gpio_output_modes(self):
        self.export()
        for args, label, value in [
            (["read", "2"], "Read", "1"),
            (["get-direction", "2"], "Get direction", "input"),
            (["set-input", "2"], "Set direction", "input"),
            (["set-output", "2"], "Set direction", "output"),
            (["set", "2", "1"], "Set", "1"),
            (["pwm", "2", "30", "100"], "Set PWM", "30Hz with 100% duty"),
        ]:
            with self.subTest(command=args):
                data = json.loads(self.invoke("-u", *args))
                self.assertEqual(data, dict(cmd=label, pin=2, val=value))
                self.assertEqual(self.invoke("-q", *args), "")
        self.assertEqual(self.invoke("set", "2", "1"), "> Set GPIO2: 1")

    def test_wrong_hardware_route_cannot_drive_an_alternate_pad(self):
        with (
            patch.object(omega, "mux_mode", return_value="pwm"),
            patch.object(omega.docks, "pwm_routes", return_value={0: 45}),
            patch.object(omega, "write") as write,
        ):
            with self.assertRaises(RuntimeError):
                self.invoke("-u", "pwm", "18", "100", "50")
            write.assert_not_called()
