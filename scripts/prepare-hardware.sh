#!/bin/bash
# Apply the board-specific additions to a clean or incremental Linux 7.4 tree.
set -euo pipefail
cd /linux
for path in drivers/clk/ralink/clk-mtmips.c include/dt-bindings/clock/mediatek,mtmips-sysc.h \
    drivers/pinctrl/Makefile drivers/spi/spidev.c drivers/gpio/gpio-mt7621.c drivers/nvmem/Makefile drivers/net/wireless/mediatek/mt76/mt7603/soc.c; do
    test -f "$path.upstream" || cp "$path" "$path.upstream"
    cp "$path.upstream" "$path"
done
patch --batch -p1 </work/patches/101-clk-ralink-mtmips-add-pwm-clocks-for-mt76x8.patch
cp /work/src/omega-pins.c drivers/pinctrl/omega-pins.c
echo 'obj-$(CONFIG_SOC_MT7620) += omega-pins.o' >>drivers/pinctrl/Makefile
cp /work/src/omega-factory.c drivers/nvmem/omega-factory.c
echo 'obj-$(CONFIG_SOC_MT7620) += omega-factory.o' >>drivers/nvmem/Makefile
python3 - <<'PY'
from pathlib import Path

def inject(path, marker, code):
    p = Path(path)
    source = p.read_text()
    assert source.count(marker) == 1, marker
    p.write_text(source.replace(marker, marker + "\n" + code))

inject("drivers/spi/spidev.c", "static const struct spi_device_id spidev_spi_ids[] = {",
       '\t{ .name = "omega2-expansion" },')
inject("drivers/spi/spidev.c", "static const struct of_device_id spidev_dt_ids[] = {",
       '\t{ .compatible = "onion,omega2-expansion", .data = &spidev_of_check },')
# Bookworm AVRDUDE 7.1 linuxgpio accepts at most 400. Dynamic global GPIO
# numbers start at 512. Match Onion's numbering on this board only.
inject("drivers/gpio/gpio-mt7621.c", "\trg->chip.gc.offset = bank * MTK_BANK_WIDTH;", """
	if (of_machine_is_compatible("onion,omega2+"))
		rg->chip.gc.base = bank * MTK_BANK_WIDTH;""")
# mt7603 normally falls back to OTP when no EEPROM is available. Defer
# probing while the external factory NVMEM provider is still binding.
soc = "drivers/net/wireless/mediatek/mt76/mt7603/soc.c"
inject(soc, "#include <linux/kernel.h>", "#include <linux/nvmem-consumer.h>")
inject(soc, "\tint ret;", """
	if (device_property_present(&pdev->dev, "nvmem-cells")) {
		struct nvmem_cell *cell = nvmem_cell_get(&pdev->dev, "eeprom");

		if (IS_ERR(cell))
			return dev_err_probe(&pdev->dev, PTR_ERR(cell),
					     "waiting for factory EEPROM\\n");
		nvmem_cell_put(cell);
	}
""")
PY
