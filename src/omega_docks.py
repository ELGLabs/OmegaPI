# SPDX-License-Identifier: GPL-2.0-only OR AGPL-3.0-only
"""Read-only Omega2 Dock description shared by omega and Onion Console.

The header arrays use the orientation in Onion's Omega2 hardware diagrams,
not Raspberry Pi numbering or the original AR9331 Omega signal names.
"""

from pathlib import Path

DEFAULT = "arduino-2"
NAMES = {
    "arduino-2": "Arduino Dock 2",
    "expansion": "Expansion Dock",
    "power": "Power Dock",
    "power-2": "Power Dock 2",
    "breadboard": "Breadboard Dock",
    "mini": "Mini Dock",
    "arduino": "Arduino Dock (v1)",
    "omega2": "Omega2 / Omega2+",
    "omega2s": "Omega2S / Omega2S+",
}
TOP = (
    "5V",
    11,
    "USB+",
    "USB-",
    "TX-",
    "TX+",
    "RX-",
    "RX+",
    18,
    19,
    4,
    5,
    "GND",
    "5V",
    "3.3V",
)
BOTTOM = ("GND", "3.3V", "N/C", 3, 2, 46, 45, 9, 8, 7, 6, 1, 0, "RST", "GND")
SOCKET = (
    ("GND", 11, 3, 2, 17, 16, 15, 46, 45, 9, 8, 7, 6, 1, 0, "RST"),
    (
        "GND",
        "VIN",
        "USB+",
        "USB-",
        13,
        12,
        38,
        "VOUT",
        "TX-",
        "TX+",
        "RX-",
        "RX+",
        18,
        19,
        4,
        5,
    ),
)
SMD = (
    (
        "GND",
        "USB-",
        "USB+",
        29,
        28,
        27,
        26,
        25,
        24,
        23,
        22,
        21,
        20,
        19,
        18,
        17,
        16,
        15,
        14,
        "TX-",
        "TX+",
        "RX-",
        "RX+",
        13,
        12,
    ),
    (11, 10, 8, 9, 7, 6, "VFLASH", 5, 4, 3, 2, 1, 0),
    (
        "GND",
        36,
        37,
        38,
        "RST",
        39,
        40,
        "3.3V",
        "3.3V",
        "TX-",
        "TX+",
        "RX+",
        "RX-",
        "CLK-",
        "CLK+",
        41,
        42,
        43,
        44,
        45,
        46,
        "GND",
        "GND",
        "ANT",
        "GND",
    ),
)
LABELS = {
    0: "SDI",
    1: "SDO",
    2: "WS",
    3: "CLK",
    4: "SCL",
    5: "SDA",
    6: "CS1",
    7: "SCK",
    8: "MOSI",
    9: "MISO",
    10: "CS0",
    11: "Reset V+",
    12: "TX0",
    13: "RX0",
    18: "PWM0",
    19: "PWM1",
    20: "TX2",
    21: "RX2",
    22: "WP",
    23: "CD",
    24: "D1",
    25: "D0",
    26: "CLK",
    27: "CMD",
    28: "D3",
    29: "D2",
    36: "PERST",
    37: "REFCLK",
    38: "SW_RST",
    43: "EPHY",
    44: "WLED",
    45: "TX1",
    46: "RX1",
}
# Mode order follows the board device tree. The first entry is the boot mode.
GROUPS = {
    "i2s": ((0, 1, 2, 3), ("gpio", "i2s", "pcm")),
    "i2c": ((4, 5), ("i2c", "gpio")),
    "spi_cs1": ((6,), ("spi_cs1", "gpio", "refclk")),
    "spi_s": ((14, 15, 16, 17), ("gpio", "spi_s", "pwm01_uart2")),
    "pwm0": ((18,), ("gpio", "pwm")),
    "pwm1": ((19,), ("gpio", "pwm")),
    "uart2": ((20, 21), ("uart", "gpio", "pwm23")),
    "refclk": ((37,), ("gpio", "refclk")),
    "ephy": ((43,), ("gpio", "ephy")),
    "uart1": ((45, 46), ("uart", "gpio", "pwm01")),
}
FIXED = {"uart0": "uart", "wled": "gpio", "spi": "spi", "sdmode": "sdxc"}
BY_PIN = {pin: g for g, (pins, _) in GROUPS.items() for pin in pins}
# Additional SoC lines available to the CLI. Header diagrams never invent pads.
PADS = tuple(sorted((*BY_PIN, 11, 35, 36, 39, 40, 41, 42)))
W1 = (0, 1, 2, 3, 4, 5, 6, 14, 18, 20, 21, 35, 36, 37, 39, 40, 41, 42, 43, 45)
ISP = (15, 16, 17, 19)
RGB = (17, 16, 15)
ROOT = Path("/sys/bus/platform/devices")
PROFILE = Path("/etc/omegapi/dock")
ONEWIRE = Path("/sys/kernel/omegapi_w1/gpio")


def header(dock):
    if dock in ("breadboard", "omega2"):
        return "socket", SOCKET
    if dock == "omega2s":
        return "smd", SMD
    if dock in ("mini", "arduino"):
        return "none", ()
    if dock not in NAMES:
        raise ValueError("Unknown Dock")
    top = list(TOP)
    if dock == "power":
        top[8] = "GND"
    if dock in ("power", "arduino-2"):
        top[9] = "GND"
    return "expansion", (tuple(top), BOTTOM)


def selected(profile=PROFILE):
    try:
        name = profile.read_text().strip()
    except FileNotFoundError:
        return DEFAULT
    if name not in NAMES:
        raise RuntimeError(
            "Invalid /etc/omegapi/dock. Check the carrier before continuing"
        )
    return name


def reserved(dock):
    if dock not in NAMES:
        raise ValueError("Unknown Dock")
    use = {
        7: "SPI",
        8: "SPI",
        9: "SPI",
        10: "SPI",
        12: "UART0",
        13: "UART0",
        38: "SW_RST",
        44: "WLED",
        **{pin: "SD" for pin in range(22, 30)},
    }
    if dock not in ("omega2s", "omega2"):
        use[11] = "Reset V+"
    if dock == "arduino-2":
        use.update(zip(ISP, ("AVR SCK", "AVR MOSI", "AVR MISO", "AVR RESET")))
    elif dock == "arduino":
        use[19] = "AVR select"
    elif dock == "power":
        use.update({16: "BAT0", 18: "BAT1", 19: "BAT EN"})
    elif dock == "power-2":
        use[16] = "BAT EN"
    return use


def file_for(group, root=ROOT):
    return root / ("omega-mux-" + group.replace("_", "-")) / "mode"


def current(group, root=ROOT):
    if group in FIXED:
        return FIXED[group]
    path = file_for(group, root)
    try:
        mode = path.read_text().strip()
    except FileNotFoundError:
        # Early images only have two mux nodes. A missing driver on a new
        # kernel is an error, not permission to drive a possibly shared pad.
        if (root / "omega-mux-pwm0/modes").exists() or path.parent.exists():
            return "unavailable"
        if group in ("pwm0", "uart2", "ephy"):
            return "unavailable"
        return GROUPS[group][1][0]
    if mode not in GROUPS[group][1]:
        raise RuntimeError(f"Unexpected {group} mode")
    return mode


def choices(group, dock, root=ROOT):
    if group in FIXED:
        return ()
    pins, modes = GROUPS[group]
    if reserved(dock).keys() & set(pins):
        return ()
    path = file_for(group, root)
    if not path.is_file():
        return ()
    try:
        supported = path.with_name("modes").read_text().split()
    except FileNotFoundError:
        supported = modes if group in ("pwm0", "uart2") else ()
    if group == "uart1" and dock == "arduino-2":
        # RX1 is connected to the ATmega TX driver.
        modes = ("uart", "gpio")
    return tuple(m for m in modes if m in supported)


def candidates(dock, root=ROOT):
    blocked = reserved(dock)
    for p in PADS:
        if p in blocked:
            continue
        if p in (39, 40, 41, 42, 43) and (
            dock != "omega2s" or not file_for("ephy", root).exists()
        ):
            continue
        if p in (4, 5, 6, 45, 46) and not file_for(BY_PIN[p], root).is_file():
            continue
        yield p


def inputs_only(dock):
    # The Dock's ATmega can drive TX and the open-drain I2C lines. The Power
    # Dock 2 ADC also shares I2C. Never put a push-pull driver on those lines.
    return {"arduino-2": (4, 5, 46), "arduino": (4, 5), "power-2": (4, 5)}.get(dock, ())


def require_bus(group, mode, root=ROOT):
    if current(group, root) != mode:
        raise RuntimeError(f"Select 'omega mux set {group} {mode}' first")


def snapshot(dock=None, root=ROOT, onewire=ONEWIRE):
    dock = dock or selected()
    kind, rows = header(dock)
    modes = {g: current(g, root) for g in GROUPS}
    allowed = {g: choices(g, dock, root) for g in GROUPS}
    available = [
        p
        for p in candidates(dock, root)
        if p not in BY_PIN or modes[BY_PIN[p]] == "gpio"
    ]
    inputs = inputs_only(dock)
    output = [p for p in available if p not in inputs]
    new = file_for("pwm0", root).with_name("modes").exists()
    wire = W1 if new else (0, 1, 2, 3, 14, 35, 36, 37)
    labels = dict(LABELS)
    if dock in ("omega2s", "omega2"):
        labels.pop(11)
    if dock == "expansion":
        labels.update(zip(RGB, ("Red", "Green", "Blue")))
    if dock == "arduino-2":
        labels.update({45: "TX1 · D0", 46: "RX1 · D1", 4: "SCL · A5", 5: "SDA · A4"})
    return dict(
        id=dock,
        names=NAMES,
        layout=kind,
        rows=rows,
        labels=labels,
        groups=BY_PIN,
        reserved=reserved(dock),
        pins=available,
        outputs=output,
        inputs=inputs,
        mux=modes,
        options=allowed,
        channels=pwm_routes(modes, dock),
        w1pins=[p for p in output if p in wire and onewire.is_file()],
        newKernel=new,
    )


def pwm_routes(modes, dock):
    routes = {}
    for channel, pin in enumerate((18, 19)):
        if modes.get(f"pwm{channel}") == "pwm" and pin not in reserved(dock):
            routes[channel] = pin
    if modes.get("uart2") == "pwm23":
        routes.update({2: 20, 3: 21})
    if modes.get("uart1") == "pwm01" and dock != "arduino-2":
        routes.update({0: 45, 1: 46})
    if modes.get("spi_s") == "pwm01_uart2" and not set(ISP[:3]).intersection(
        reserved(dock)
    ):
        routes.update({0: 14, 1: 15})
    return routes
