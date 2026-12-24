// SPDX-License-Identifier: GPL-2.0-only
/* Test-only ATmega328P ISP peripheral. Included in Malta gpio-sim.c,
 * never the board kernel. See ATmega328P data sheet, tables 27-15/27-17.
 * Line 31 models connecting the Dock. Line 30 models the wrong device.
 * No write commands are implemented. Expose any unexpected command in dmesg.
 */
struct test_avr {
	u32 command;
	u8 bits;
	u8 reply;
	bool enabled;
};

static void avr_output(struct test_avr *avr, unsigned long *levels,
		       unsigned int offset, int value)
{
	static const u8 signature[3] = { 0x1e, 0x95, 0x0f };
	u32 op, address;

	if (!test_bit(31, levels) || (offset != 15 && offset != 19))
		return;

	/* The Arduino Dock transistor inverts RESET. */
	if (offset == 19) {
		*avr = (struct test_avr){};
		__clear_bit(17, levels);
		return;
	}
	if (!test_bit(19, levels) || !value || test_bit(15, levels))
		return;

	/* Rising SCK edge. The AVR samples MOSI MSB first. The host samples
	 * MISO while SCK is high. Shift back the previous byte's response.
	 */
	__assign_bit(17, levels, !!(avr->reply & 0x80));
	avr->reply <<= 1;
	avr->command = (avr->command << 1) | !!test_bit(16, levels);
	avr->bits++;
	if (avr->bits == 16 && avr->command == 0xac53)
		avr->reply = 0x53;

	if (avr->bits == 24 && avr->enabled) {
		op = avr->command >> 16;
		address = avr->command & 0xffff;
		switch (op) {
		case 0x30:
			if (address < ARRAY_SIZE(signature))
				avr->reply = signature[address];
			if (address == 2 && test_bit(30, levels))
				avr->reply = 0x14; /* Not the 328P */
			break;
		case 0x20:
		case 0x28:
			/* Sixteen known bytes, then blank flash. */
			avr->reply = address < 8 ? address * 2 + (op == 0x28) : 0xff;
			break;
		case 0x50:
		case 0x58:
			avr->reply = 0xff;
			break;
		case 0xac:
			if ((address >> 8) == 0x53)
				break;
			fallthrough;
		default:
			pr_err("Omega-ISP unexpected command %06x\n", avr->command);
		}
	}
	if (avr->bits == 32) {
		if (avr->command == 0xac530000)
			avr->enabled = true;
		avr->bits = 0;
		avr->command = 0;
	}
}
