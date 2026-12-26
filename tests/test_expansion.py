# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the user interfaces without addressing any real I2C device."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import expansion_cli as cli
from OmegaExpansion import AdcExp, oledExp, pwmExp, relayExp


class ExpansionTests(unittest.TestCase):
    def test_relay_dip_and_address(self):
        for code in range(8):
            with self.subTest(code=code):
                first = cli.parse("relay-exp", ["-s", f"{code:03b}", "0", "on"])
                second = cli.parse("relay-exp", ["-a", f"{39 - code:x}", "0", "1"])
                self.assertEqual(cli.relay_plan(first), cli.relay_plan(second))
                self.assertEqual(cli.relay_plan(first)[0][1], (7 - code, 0, 1))
        opt = cli.parse("relay-exp", ["-i", "all", "off"])
        self.assertEqual(
            cli.relay_plan(opt),
            [(relayExp.driverInit, (7,)), (relayExp.setAllChannels, (7, 0))],
        )
        with patch.object(relayExp, "readChannel", side_effect=[1, 0]):
            result = cli.execute("relay-exp", cli.parse("relay-exp", ["read", "all"]))
        self.assertEqual(result, {"RELAY0": "ON", "RELAY1": "OFF"})

    def test_pwm_frequency_duty_and_period(self):
        req = cli.parse("pwm-exp", ["-i", "-f", "100", "all", "33.33", "4"])
        self.assertEqual(
            cli.pwm_plan(req),
            [
                (pwmExp.driverInit, ()),
                (pwmExp.setFrequency, (100.0,)),
                (pwmExp.setupDriver, (-1, 33.33, 4)),
            ],
        )
        period = cli.parse("pwm-exp", ["-p", "1", "1.5", "20"])
        self.assertEqual(
            cli.pwm_plan(period),
            [(pwmExp.setFrequency, (50,)), (pwmExp.setupDriver, (1, 7.5, 0))],
        )

    def test_oled_chaining(self):
        opt = cli.parse(
            "oled-exp",
            [
                "-i",
                "-c",
                "cursor",
                "1,2",
                "write",
                "Hello",
                "writeByte",
                "0xf",
                "scroll",
                "stop",
            ],
        )
        self.assertEqual(
            cli.oled_plan(opt),
            [
                (oledExp.driverInit, ()),
                (oledExp.clear, ()),
                (oledExp.setCursor, (1, 2)),
                (oledExp.write, ("Hello",)),
                (oledExp.writeByte, (15,)),
                (oledExp.scrollStop, ()),
            ],
        )

    def test_invalid_commands_never_initialize_hardware(self):
        for cmd, args in [
            ("relay-exp", ["-i", "-s", "1111", "1", "on"]),
            ("relay-exp", ["-i", "-a", "28", "0", "1"]),
            ("relay-exp", ["-i", "2", "off"]),
            ("oled-exp", ["-i", "cursor", "7,21"]),
            ("oled-exp", ["-i", "writeByte", "256"]),
            ("pwm-exp", ["-i", "16", "20"]),
            ("pwm-exp", ["-i", "-f", "nan", "0", "10"]),
            ("pwm-exp", ["-i", "1", "110"]),
            ("pwm-exp", ["-p", "1", "500", "100"]),
        ]:
            with (
                self.subTest(command=cmd, args=args),
                patch("OmegaExpansion._exp.library") as lib,
            ):
                with self.assertRaises(ValueError):
                    cli.execute(cmd, cli.parse(cmd, args))
                lib.assert_not_called()

    def test_adc_signed_results_and_voltage(self):
        with (
            patch("OmegaExpansion.AdcExp.time.sleep"),
            patch("OmegaExpansion.AdcExp._Bus") as bus,
        ):
            dev = bus.return_value
            dev.writeBytes.return_value = 0
            dev.readBytes.return_value = [0x40, 0]
            adc = AdcExp.AdcExp(0x49)
            self.assertAlmostEqual(adc.read_voltage(3), 3.072)
            dev.writeBytes.assert_called_once_with(0x49, 1, [0xF1, 0x83])
            readings = cli.execute(
                "adc-exp", cli.parse("adc-exp", ["-s", "0x49", "all"])
            )
            self.assertEqual(readings, {"volts": [3.072] * 4, "switch": 1})
            self.assertEqual(
                [r.args[2][0] for r in dev.writeBytes.call_args_list[-4:]],
                [0xC1, 0xD1, 0xE1, 0xF1],
            )
            dev.readBytes.return_value = [0xFF, 0xFE]
            self.assertEqual(adc.read_adc_difference(0), -2)
            dev.writeBytes.return_value = 1
            with self.assertRaises(OSError):
                adc.start_adc(0)
            for ch in (-1, 4, True):
                with self.assertRaises(ValueError):
                    adc.read_voltage(ch)
            self.assertEqual(cli.adc_address("0x49"), 0x49)
            with self.assertRaises(ValueError):
                cli.adc_address("0x50")

    def test_adc_comparator_and_power_dock(self):
        with (
            patch("OmegaExpansion.AdcExp.time.sleep"),
            patch("OmegaExpansion.AdcExp._Bus") as bus,
        ):
            dev = bus.return_value
            dev.writeBytes.return_value = 0
            dev.readBytes.return_value = [0x20, 0]
            adc = AdcExp.AdcExp()
            adc.start_adc_comparator(1, 100, -100)
            self.assertEqual(
                [call.args[1] for call in dev.writeBytes.call_args_list], [3, 2, 1]
            )
        with patch.object(cli, "_Bus") as bus:
            bus.return_value.readBytes.return_value = [0x08, 0]
            self.assertAlmostEqual(cli.power_voltage(), 2.0625)
            bus.return_value.readBytes.assert_called_once_with(0x4D, 0, 2)
