# Onion expansion support

These libraries run on Debian's i2c-dev bus. The headers, MCP23008, relay, PWM and debug routines, OLED font and initialization sequence are adapted from [OnionIoT/i2c-exp-driver](https://github.com/OnionIoT/i2c-exp-driver/tree/0379a6ee3c7fe8ce54e8bf161e8ec7a448fc3572) under the [GNU Affero General Public License v3](COPYING). The revisions by ELGLabs in December 2026 replace the transport with Linux combined transactions, isolate display state, validate arguments, add a bounded LCD loader and build shared libraries for Debian mipsel.

The matching Python bindings in `src/OmegaExpansion` and the separate `omega-expansion` executable use the same license. The web console invokes the installed commands as separate processes. The ADC reader is a separate Python implementation for the ADS1115.

Build the libraries with `bash scripts/build-expansion.sh OUTPUT_DIRECTORY` in the cross-compiler container. Headers install in `/usr/include`. Link against `-lonioni2c`, `-lonionpwmexp`, `-lonionrelayexp` or `-lonionoledexp`. The corresponding sources and license are included with the OmegaPI release.

See [Expansion commands](../../docs/expansions.md) before attaching hardware.
