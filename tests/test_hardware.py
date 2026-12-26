import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import omega
import payload
import ram_uart


class HardwareTests(unittest.TestCase):
    paired = bytes(32) + b"OmegaPI-0123456789abcdef-000001\0"

    def parse(self, line):
        return omega.parser().parse_args(line.split())

    def test_w1_pin_ownership(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(omega, "ONEWIRE", Path(tmp) / "master"),
            patch.object(omega, "GPIO", Path(tmp)),
            patch.object(omega, "check_bank"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(RuntimeError, "matching"):
                omega.onewire(self.parse("w1 status"))
            omega.ONEWIRE.write_text("off")
            with (
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                self.parse("w1 attach 19")
            (Path(tmp) / "gpio14").mkdir()
            with self.assertRaisesRegex(RuntimeError, "exported"):
                omega.onewire(self.parse("w1 attach 14"))
            omega.onewire(self.parse("w1 attach 35"))
            self.assertEqual(omega.read(omega.ONEWIRE), "35")
            with self.assertRaisesRegex(RuntimeError, "off"):
                omega.onewire(self.parse("w1 attach 36"))
            omega.onewire(self.parse("w1 off"))
            self.assertEqual(omega.read(omega.ONEWIRE), "off")

    def test_custom_led_blink_and_restore(self):
        self.assertEqual(
            omega.morse_pattern("a b"),
            [
                (1, 1),
                (0, 1),
                (1, 3),
                (0, 7),
                (1, 3),
                (0, 1),
                (1, 1),
                (0, 1),
                (1, 1),
                (0, 1),
                (1, 1),
            ],
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(omega, "LED", Path(tmp)),
        ):
            light = Path(tmp)
            for invalid in (
                "morse ?",
                "morse 000000000 --unit-ms 500",
                "timer --off-ms -1",
            ):
                with self.assertRaises(ValueError):
                    omega.led(self.parse("led " + invalid))
                self.assertFalse(list(light.iterdir()))
            omega.led(self.parse("led timer --on-ms 75 --off-ms 120"))
            (light / "trigger").write_text("none [timer] heartbeat")
            with (
                patch("omega.time.sleep", side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                omega.led(self.parse("led morse SOS"))
            self.assertEqual(omega.read(light / "trigger"), "timer")
            self.assertEqual(omega.read(light / "delay_on"), "75")
            self.assertEqual(omega.read(light / "delay_off"), "120")
            (light / "trigger").write_text("[none] timer heartbeat")
            (light / "brightness").write_text("1")
            with patch("omega.time.sleep") as sleep:
                omega.led(self.parse("led morse SOS"))
                self.assertEqual(
                    sum(round(c.args[0] * 1000) for c in sleep.call_args_list), 4050
                )
            self.assertEqual(omega.read(light / "brightness"), "1")

    def test_safe_defaults(self):
        reserved = {
            4,
            5,
            6,
            7,
            8,
            9,
            10,
            11,
            12,
            13,
            15,
            16,
            17,
            19,
            38,
            44,
            45,
            46,
        }
        self.assertFalse(set(omega.PINS) & reserved)
        with contextlib.redirect_stderr(io.StringIO()):
            for pin in reserved:
                with self.assertRaises(SystemExit):
                    self.parse(f"gpio set {pin} 1")

    def test_shared_pads_start_as_peripherals(self):
        with (
            patch.object(omega, "check_bank"),
            patch.object(omega, "mux_mode", return_value="uart"),
            patch.object(omega, "write") as write,
        ):
            for pin in (18, 20, 21):
                with self.assertRaisesRegex(RuntimeError, "Select"):
                    omega.gpio(self.parse(f"gpio set {pin} 1"))
            write.assert_not_called()

    def test_compat_names(self):
        for cmd in ("gpioctl dirout-high 2", "fast-gpio set 2 1"):
            program, *argv = cmd.split()
            args = omega.arguments(program, argv)
            self.assertEqual(
                (args.func, args.mode, args.pin, args.value), (omega.gpio, "set", 2, 1)
            )
        args = omega.arguments("fast-gpio", ["pwm", "20", "1200", "40"])
        self.assertEqual((args.channel, args.hz, args.percent), (2, 1200, 40))
        args = omega.arguments("fast-gpio", ["pwm", "14", "60", "25"])
        self.assertEqual(
            (args.func, args.pin, args.hz, args.percent), (omega.soft_pwm, 14, 60, 25)
        )
        args = omega.arguments("omega2-ctrl", ["gpiomux", "set", "uart2", "gpio"])
        self.assertEqual(
            (args.func, args.group, args.function), (omega.mux, "uart2", "gpio")
        )
        args = omega.arguments("arduino-dock", ["signature"])
        self.assertEqual((args.func, args.mode), (omega.arduino, "signature"))
        with self.assertRaises(ValueError):
            omega.arguments("fast-gpio", ["pwm", "19", "1200", "40"])
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                omega.arguments("gpioctl", ["dirout-high", "19"])
            with self.assertRaises(SystemExit):
                omega.arguments("omega2-ctrl", ["gpiomux", "set", "uart0", "gpio"])

    def test_software_pwm_rejects_bad_timing_before_pin_access(self):
        with patch.object(omega, "gpio") as gpio:
            for hz, percent in (
                (0, 10),
                (9999, 1),
                (1000, 99),
                (210, 2),
                (10, -1),
                (1, 101),
            ):
                with self.assertRaises(ValueError):
                    omega.soft_pwm(self.parse(f"soft-pwm 14 {hz} {percent}"))
            gpio.assert_not_called()
            for level in (0, 1):
                omega.soft_pwm(self.parse(f"soft-pwm 1 25 {level * 100}"))
                action = gpio.call_args.args[0]
                self.assertEqual(
                    (action.mode, action.pin, action.value), ("set", 1, level)
                )

    def test_in_use_pwm_cannot_change(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(omega, "MUX", Path(tmp)),
            patch.object(omega, "pwm_chip", return_value=Path(tmp)),
        ):
            mode = omega.mux_file("pwm0")
            mode.parent.mkdir()
            mode.write_text("pwm")
            busy = Path(tmp) / "pwm0"
            busy.mkdir()
            with self.assertRaisesRegex(RuntimeError, "Release"):
                omega.mux(self.parse("mux set pwm0 gpio"))
            self.assertEqual(mode.read_text(), "pwm")
            busy.rmdir()
            omega.mux(self.parse("mux set pwm0 gpio"))
            self.assertEqual(mode.read_text(), "gpio\n")

    def test_onion_read_format(self):
        with (
            patch.object(omega, "check_bank"),
            patch.object(omega, "pin_info", return_value="1"),
        ):
            for program, operation, message in (
                ("gpioctl", "get", "Pin 0 is HIGH"),
                ("fast-gpio", "read", "> Read GPIO0: 1"),
            ):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    omega.gpio(omega.arguments(program, [operation, "0"]))
                self.assertEqual(output.getvalue().strip(), message)

    @patch.object(omega, "check_bank")
    @patch.object(omega, "run")
    def test_signature_does_not_program(self, run, check):
        omega.arduino(self.parse("arduino signature"))
        args = run.call_args.args
        self.assertIn("-n", args)
        self.assertIn("signature:r:-:h", args)
        self.assertFalse(any(":w:" in item or item in ("-e", "-F") for item in args))
        with self.assertRaises(ValueError):
            omega.arduino(
                self.parse("arduino flash " + str(ROOT / "src/avrdude-omega.conf"))
            )
        run.assert_called_once()

    def test_ssid_validation(self):
        for name in ["x\ninterface=bad", "x" * 33, " ", ""]:
            with self.assertRaises(ValueError):
                omega.password_key(name, True)

    def test_config_private(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(omega, "RUN", Path(tmp)),
        ):
            path = Path(omega.config("test.conf", "unit"))
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.read_text(), "unit")

    def test_side_by_side(self):
        self.assertNotEqual(payload.name_for(b"old"), payload.name_for(b"new"))
        self.assertRegex(payload.name_for(b"new"), r"^debian12-[a-f0-9]{16}\.sqfs$")
        with self.assertRaises(ValueError):
            payload.carrier_name("../test")

    @patch.object(ram_uart, "install")
    @patch.object(ram_uart, "cmd", return_value=b"Application terminated, rc = 0x5")
    def test_missing_sd(self, cmd, install):
        self.assertFalse(ram_uart.read_sd(None, lambda x: None, self.paired))
        self.assertEqual(cmd.call_args.args[1], "go a1000000 0123456789abcdef")

    @patch.object(ram_uart, "install")
    @patch.object(ram_uart, "cmd", return_value=b"Application terminated, rc = 0x0")
    @patch.object(ram_uart, "check_crc", side_effect=RuntimeError("mismatch"))
    def test_card_crc_failure_stops(self, check, cmd, install):
        with self.assertRaisesRegex(RuntimeError, "mismatch"):
            ram_uart.read_sd(None, lambda x: None, self.paired)
        check.assert_called_once_with(None, 0x82000000, self.paired)
