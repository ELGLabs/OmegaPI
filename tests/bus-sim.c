// SPDX-License-Identifier: GPL-2.0-only
/* Isolated Malta guest only. Register a 256-byte I2C register peripheral
 * and an SPI CS1 target that accepts half-duplex messages. */
#include <linux/device.h>
#include <linux/i2c.h>
#include <linux/init.h>
#include <linux/spi/spi.h>

static int reg_xfer(struct i2c_adapter *adap, struct i2c_msg *msgs, int n)
{
	static u8 memory[256];
	u8 pos;
	int i;

	if (n < 1 || n > 2 || msgs[0].addr != 0x2a || !msgs[0].len ||
	    (msgs[0].flags & I2C_M_RD))
		return -ENXIO;
	pos = msgs[0].buf[0];
	if (n == 1) {
		for (i = 1; i < msgs[0].len; ++i)
			memory[pos++] = msgs[0].buf[i];
	} else {
		if (msgs[1].addr != 0x2a || !(msgs[1].flags & I2C_M_RD) ||
		    msgs[0].len != 1)
			return -EINVAL;
		for (i = 0; i < msgs[1].len; ++i)
			msgs[1].buf[i] = memory[pos++];
	}
	return n;
}

static u32 capabilities(struct i2c_adapter *adap)
{
	return I2C_FUNC_I2C;
}

static const struct i2c_algorithm algorithm = {
	.xfer = reg_xfer,
	.functionality = capabilities,
};
static struct i2c_adapter adapter = {
	.algo = &algorithm,
	.name = "OmegaPI simulated registers",
	.nr = 0,
};

static int spi_exchange(struct spi_controller *host, struct spi_message *msg)
{
	struct spi_transfer *tx, *rx;
	const u8 *data;
	u8 *out;
	int i;

	msg->status = -EINVAL;
	if (spi_get_chipselect(msg->spi, 0) != 1 ||
	    list_count_nodes(&msg->transfers) != 2)
		goto done;
	tx = list_first_entry(&msg->transfers, struct spi_transfer, transfer_list);
	rx = list_last_entry(&msg->transfers, struct spi_transfer, transfer_list);
	if (!tx->len || !rx->len || tx->rx_buf || rx->tx_buf || tx->cs_change ||
	    !tx->tx_buf || !rx->rx_buf || tx->bits_per_word != 8 ||
	    tx->speed_hz != rx->speed_hz || msg->spi->mode != SPI_MODE_0)
		goto done;
	data = tx->tx_buf;
	out = rx->rx_buf;
	for (i = 0; i < rx->len; ++i)
		out[i] = data[i % tx->len] ^ 0xa5;
	msg->actual_length = tx->len + rx->len;
	msg->status = 0;
done:
	spi_finalize_current_message(host);
	return 0;
}

static int __init omega_test_buses(void)
{
	struct spi_board_info info = {
		.modalias = "omega2-expansion",
		.max_speed_hz = 10000000,
		.chip_select = 1,
	};
	struct device *root = root_device_register("omegapi-test-buses");
	struct spi_controller *bus;
	int ret;

	if (IS_ERR(root))
		return PTR_ERR(root);
	adapter.dev.parent = root;
	ret = i2c_add_numbered_adapter(&adapter);
	if (ret)
		goto unregister;
	bus = spi_alloc_host(root, 0);
	if (!bus) {
		ret = -ENOMEM;
		goto detach;
	}
	bus->bus_num = 0;
	bus->num_chipselect = 2;
	bus->bits_per_word_mask = SPI_BPW_MASK(8);
	bus->transfer_one_message = spi_exchange;
	ret = spi_register_controller(bus);
	if (ret) {
		spi_controller_put(bus);
		goto detach;
	}
	if (spi_new_device(bus, &info))
		return 0;
	ret = -ENODEV;
	spi_unregister_controller(bus);
detach:
	i2c_del_adapter(&adapter);
unregister:
	root_device_unregister(root);
	return ret;
}
late_initcall(omega_test_buses);
