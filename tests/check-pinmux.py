#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare the built DTB to the MT7688 pin fields and OmegaPI command table."""

from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import omega_docks as docks

# Bit offset from GPIO1_MODE, mask, functions in hardware encoding order.
# GPIO2_MODE follows it at byte offset 4. See OnionIoT/omega2-ctrl gpiomux.h.
FIELDS = {
    "i2s": (6, 3, ("i2s", "gpio", "pcm")),
    "i2c": (20, 3, ("i2c", "gpio")),
    "spi_cs1": (4, 3, ("spi_cs1", "gpio", "refclk")),
    "spi_s": (2, 3, ("spi_s", "gpio", None, "pwm01_uart2")),
    "uart1": (24, 3, ("uart", "gpio", "pwm01")),
    "uart2": (26, 3, ("uart", "gpio", "pwm23")),
    "pwm0": (28, 3, ("pwm", "gpio")),
    "pwm1": (30, 3, ("pwm", "gpio")),
    "refclk": (18, 1, ("refclk", "gpio")),
    "ephy": (34, 3, ("ephy", "gpio")),
}
PINCTRL = "/palmbus@10000000/pinmux@60"
GPIO = "/palmbus@10000000/gpio@600"


def verify(dtb):
    def get(node, prop=None, *flags):
        args = ["-l"] if prop is None else flags
        suffix = [prop] if prop is not None else []
        return subprocess.check_output(
            ["fdtget", *args, dtb, node, *suffix], text=True
        ).split()

    def cells(node, prop):
        return tuple(map(int, get(node, prop, "-tu")))

    (controller,) = cells(GPIO, "phandle")
    states = {}
    for child in get(PINCTRL):
        node = PINCTRL + "/" + child
        refs = get(node, "phandle", "-tu", "-d", "0")
        if refs != ["0"]:
            states[int(refs[0])] = cells(node, "pinctrl-single,bits")

    names = {docks.file_for(key).parent.name for key in docks.GROUPS}
    assert {n for n in get("/") if n.startswith("omega-mux-")} == names
    assert FIELDS.keys() == docks.GROUPS.keys()
    fields = 0
    lines = set()
    routes = 0
    for group, (bit, mask, functions) in FIELDS.items():
        node = "/" + docks.file_for(group).parent.name
        pads, modes = docks.GROUPS[group]
        assert cells(node, "lines-gpios") == tuple(
            value for pad in pads for value in (controller, pad, 0)
        ), group
        assert not set(pads) & lines, group
        lines.update(pads)
        assert not fields & (mask << bit), group
        fields |= mask << bit
        assert tuple(get(node, "onion,modes", "-ts")) == modes, group
        assert get(node, "pinctrl-names", "-ts") == ["default", *modes[1:]], group
        for i, mode in enumerate(modes):
            (ref,) = cells(node, "pinctrl-" + str(i))
            assert states[ref] == (
                bit // 32 * 4,
                functions.index(mode) << (bit % 32),
                mask << (bit % 32),
            ), (group, mode)
            routes += 1

    # NOR, UART0, reset, SD and system LED stay under their kernel owners.
    assert not lines & {7, 8, 9, 10, 11, 12, 13, *range(22, 30), 38, 44}
    assert not fields & (3 | 3 << 8 | 3 << 10 | 1 << 12 | 1 << 14 | 3 << 32)
    print(f"Checked {len(FIELDS)} groups, {routes} states and {len(lines)} pads")


if __name__ == "__main__":
    verify(sys.argv[1])
