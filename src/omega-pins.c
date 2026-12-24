// SPDX-License-Identifier: GPL-2.0-only
/* Switch only the two expansion groups described by the board DT.
 * The normal pinctrl owner keeps UART0, the Dock and shared storage fixed.
 */
#include <linux/device.h>
#include <linux/gpio/consumer.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/pinctrl/consumer.h>
#include <linux/platform_device.h>

struct omega_mux {
	struct mutex lock;
	struct pinctrl *pins;
	struct gpio_descs *reserved;
	struct pinctrl_state *states[3];
	const char *names[3];
	int count;
	int active;
};

static ssize_t mode_show(struct device *dev, struct device_attribute *attr,
			 char *buf)
{
	struct omega_mux *mux = dev_get_drvdata(dev);

	return sysfs_emit(buf, "%s\n", mux->names[READ_ONCE(mux->active)]);
}

static ssize_t mode_store(struct device *dev, struct device_attribute *attr,
			  const char *buf, size_t count)
{
	struct omega_mux *mux = dev_get_drvdata(dev);
	struct gpio_descs *lines;
	int i, ret;

	for (i = 0; i < mux->count; i++)
		if (sysfs_streq(buf, mux->names[i]))
			break;
	if (i == mux->count)
		return -EINVAL;

	guard(mutex)(&mux->lock);
	if (i == mux->active)
		return count;

	/* GPIO mode is index 1. Never steal a GPIO from a consumer.
	 * Keep unused GPIO drivers tri-stated during each transition.
	 */
	lines = mux->reserved;
	if (!lines) {
		lines = gpiod_get_array(dev, "lines", GPIOD_IN);
		if (IS_ERR(lines))
			return PTR_ERR(lines);
	}
	ret = pinctrl_select_state(mux->pins, mux->states[i]);
	if (ret) {
		if (!mux->reserved)
			gpiod_put_array(lines);
		return ret;
	}
	if (i == 1) {
		gpiod_put_array(lines);
		lines = NULL;
	}
	mux->reserved = lines;
	WRITE_ONCE(mux->active, i);
	return count;
}
static DEVICE_ATTR_RW(mode);

static struct attribute *omega_mux_attrs[] = {
	&dev_attr_mode.attr, NULL
};
ATTRIBUTE_GROUPS(omega_mux);

static int omega_mux_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct omega_mux *mux;
	int i;

	mux = devm_kzalloc(dev, sizeof(*mux), GFP_KERNEL);
	if (!mux)
		return -ENOMEM;
	mutex_init(&mux->lock);
	mux->pins = devm_pinctrl_get(dev);
	if (IS_ERR(mux->pins))
		return dev_err_probe(dev, PTR_ERR(mux->pins), "pinctrl\n");
	mux->count = of_property_count_strings(dev->of_node, "onion,modes");
	if (mux->count < 2 || mux->count > ARRAY_SIZE(mux->states))
		return -EINVAL;
	for (i = 0; i < mux->count; i++) {
		const char *name;

		if (of_property_read_string_index(dev->of_node, "onion,modes",
						  i, &name))
			return -EINVAL;
		mux->names[i] = name;
		mux->states[i] = pinctrl_lookup_state(mux->pins, i ? name : "default");
		if (IS_ERR(mux->states[i]))
			return PTR_ERR(mux->states[i]);
	}
	if (strcmp(mux->names[1], "gpio"))
		return -EINVAL;

	mux->reserved = gpiod_get_array(dev, "lines", GPIOD_IN);
	if (IS_ERR(mux->reserved))
		return dev_err_probe(dev, PTR_ERR(mux->reserved), "expansion GPIOs\n");
	platform_set_drvdata(pdev, mux);
	return 0;
}

static void omega_mux_remove(struct platform_device *pdev)
{
	struct omega_mux *mux = platform_get_drvdata(pdev);

	if (mux->reserved)
		gpiod_put_array(mux->reserved);
}

static const struct of_device_id omega_mux_match[] = {
	{ .compatible = "onion,omega2-expansion-mux" }, {}
};
static struct platform_driver omega_mux_driver = {
	.probe = omega_mux_probe,
	.remove = omega_mux_remove,
	.driver = {
		.name = "omega2-mux",
		.of_match_table = omega_mux_match,
		.dev_groups = omega_mux_groups,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(omega_mux_driver);
MODULE_LICENSE("GPL");
