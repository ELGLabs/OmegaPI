"""Attach a read-only Dock test peripheral to a private Linux gpio-sim tree."""

from pathlib import Path

p = Path("drivers/gpio/gpio-sim.c")
data = p.read_text()


def inject(before, after):
    global data
    assert data.count(before) == 1, before
    data = data.replace(before, after)


inject(
    "struct gpio_sim_chip {",
    '#include "avr-sim.h"\nstruct gpio_sim_chip {\n\tstruct test_avr avr;',
)
inject(
    "\tscoped_guard(mutex, &chip->lock)\n"
    "\t\t__assign_bit(offset, chip->value_map, value);",
    """\tscoped_guard(mutex, &chip->lock) {
        if (gc->ngpio == 32)
            avr_output(&chip->avr, chip->value_map, offset, value);
        __assign_bit(offset, chip->value_map, value);
    }""",
)
p.write_text(data)
