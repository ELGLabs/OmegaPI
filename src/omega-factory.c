// SPDX-License-Identifier: GPL-2.0-only
/* Cache the first KiB of the Omega2 factory area for mt76 and Ethernet.
 * No MTD device, write operation or change to the NOR addressing mode.
 */
#include <linux/etherdevice.h>
#include <linux/module.h>
#include <linux/nvmem-provider.h>
#include <linux/spi/spi.h>
#include <linux/unaligned.h>

#define FACTORY_ADDRESS 0x40000
#define FACTORY_SIZE 1024

static int omega_read(void *data, unsigned int offset, void *dst, size_t count)
{
	if (offset > FACTORY_SIZE || count > FACTORY_SIZE - offset)
		return -EINVAL;
	memcpy(dst, (u8 *)data + offset, count);
	return 0;
}

static int omega_factory_probe(struct spi_device *spi)
{
	struct device *dev = &spi->dev;
	struct nvmem_config cfg = {
		.dev = dev,
		.name = "omega-factory",
		.id = NVMEM_DEVID_NONE,
		.size = FACTORY_SIZE,
		.stride = 1,
		.word_size = 1,
		.read_only = true,
		.root_only = true,
		.add_legacy_fixed_of_cells = true,
		.reg_read = omega_read,
	};
	u8 *data;
	int i, err;

	data = devm_kmalloc(dev, FACTORY_SIZE, GFP_KERNEL);
	if (!data)
		return -ENOMEM;

	/* The vendor bootloader leaves the MX25L25635E in 3-byte mode.
	 * Only send READ (03h). Fail closed on an unexpected factory layout.
	 */
	for (i = 0; i < FACTORY_SIZE; i += 32) {
		u32 addr = FACTORY_ADDRESS + i;
		u8 cmd[] = { 0x03, addr >> 16, addr >> 8, addr };

		err = spi_write_then_read(spi, cmd, sizeof(cmd), data + i, 32);
		if (err)
			return dev_err_probe(dev, err, "factory read failed\n");
	}
	if (get_unaligned_le16(data) != 0x7628 ||
	    !is_valid_ether_addr(data + 4))
		return dev_err_probe(dev, -EINVAL, "unexpected calibration header\n");

	cfg.priv = data;
	dev_info(dev, "MT7628 calibration available (read-only)\n");
	return PTR_ERR_OR_ZERO(devm_nvmem_register(dev, &cfg));
}

static const struct of_device_id omega_of_ids[] = {
	{ .compatible = "onion,omega2-factory" }, {}
};
static const struct spi_device_id omega_spi_ids[] = {
	{ "omega2-factory" }, {}
};
static struct spi_driver omega_factory_driver = {
	.driver = {
		.name = "omega2-factory",
		.of_match_table = omega_of_ids,
	},
	.probe = omega_factory_probe,
	.id_table = omega_spi_ids,
};
module_spi_driver(omega_factory_driver);
MODULE_LICENSE("GPL");
