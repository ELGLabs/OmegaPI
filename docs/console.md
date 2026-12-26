# OmegaPI Console

Open a browser on the Omega’s own Wi-Fi. The console works without an Internet connection. Current images include the web apps and CLI. If you already run v0.3 or v0.4.1 on a Persistent card, [update just the console and CLI](#update-a-persistent-card).

## Sign in

1. [Change the initial root password](install.md#first-boot) over SSH or UART. Change the public Wi-Fi passphrase with `omega wifi passwd` and reconnect.
2. In that trusted terminal, run `omega-web fingerprint`. Open **https://192.168.3.1/**. The board generates a self-signed certificate. Compare its SHA-256 fingerprint in your browser with the terminal output before trusting it. If they differ, stop and check the connection.
3. Use `root` and your **new Debian password**. The public setup password cannot open the console. Click an app, use the Omega button to return home and switch between open apps in the dock.

HTTP redirects to HTTPS. Both listeners bind to the board’s own access point (`ap0`). The shell and web sessions are separate. The console signs out after 15 minutes of inactivity or one hour in total. Sign out before leaving the browser. A new RAM boot creates a new certificate and loses changes.

## Share your router’s Internet connection

1. Open **Wi-Fi → Scan networks**. Choose a 2.4 GHz WPA2 network on channels 1–11. Enter its passphrase and select **Save network**.
2. Select **Apply changes → Restart Wi-Fi**. Saving alone leaves the current connection in place. Applying closes web and SSH sessions.
3. Rejoin **Omega-XXXX** when it comes back. It follows your router’s channel. Open **Wi-Fi** to check the router name and **Internet sharing**. If the router is unavailable, you can still use the local console once the Omega finishes trying the saved networks.

From UART, run `wifi reload` to apply a saved network or `wifi status` to check it. Use a router subnet that does not overlap `192.168.3.0/24`. Sharing gives devices on the Omega access to the upstream network. Change the default AP passphrase before joining a router.

### If a phone reports a connection error

- For **Failed to fetch**, stay on the Omega Wi-Fi even if Android reports no Internet. Open the [console](https://192.168.3.1/OnionOS/) in Chrome and use **Retry connection**. Check whether a save or pin change took effect before repeating it.
- If local apps work but sites do not load, reconnect to renew the DHCP lease. Run `iw dev wlan0 link` over UART to check the upstream signal. On a custom board, check the 2.4 GHz antenna with power off.

## Apps

| App | What you can do |
| --- | --- |
| Terminal | Sign in at the Debian prompt. Use the normal Debian shell. Type `exit` when done. Closing the app ends the terminal. |
| Files & Editor | Create, upload, download, rename and remove files under `/root/OmegaPI`. Edit UTF-8 text up to 256 KiB. Upload and download up to 1 MiB per file. Use SFTP for larger transfers. |
| Wi-Fi | Scan on both images. Save and prioritize routers on a Persistent card. Set the AP name, passphrase and preferred channel. **Apply changes** disconnects Wi-Fi, SSH and the web console. |
| GPIO Tool and PWM Control | Read GPIOs or explicitly change a pin, LED, mux or PWM channel. Check the connected circuit before driving outputs. |
| Arduino Dock | Check UART availability, reset the ATmega328P or read its signature. The last two actions interrupt the sketch. Use [the CLI](peripherals.md#arduino-dock-2) for serial monitoring and programming. |
| System and Settings | Check storage, memory, uptime, devices and setup instructions. |
| Calculator and Resistor Calculator | Work with integers and four-band resistor colours offline. |

**Manage apps** changes which bundled tools appear on that browser's home screen. This is a Debian port of the [open-source Onion Console](https://github.com/ELGLabs/Onion-Console/tree/OmegaPI) with an [OnionOS-style launcher](https://onion.io/getting-started-with-onionos/). It does not install OpenWrt packages or provide the Onion cloud store, arbitrary third-party apps, a factory reset or a firmware flasher.

## Command line

Run `wifisetup` for the [Onion-style menu](https://docs.onion.io/omega2-docs/connecting-to-wifi-networks-command-line.html). From SSH, stage changes until you are ready to disconnect.

```sh
wifisetup scan
wifisetup --no-reload add -ssid "Home" -encr psk2
wifisetup list
wifisetup info -ssid "Home"
wifisetup --no-reload priority -ssid "Home" -move top
wifi reload
```

Enter the passphrase at the hidden prompt. The legacy `-password` flag exposes its argument in history and process listings. Use `--password-stdin` with a pipe for scripts. WPA2 Personal on 2.4 GHz channels 1–11 is supported. A network name can contain up to 32 bytes of printable UTF-8 text. Up to 12 routers can be saved. If a router is missing, boot may take longer while the Omega tries other saved networks.

| Task | Command |
| --- | --- |
| Edit or remove a router | `wifisetup edit -ssid "Home"` or `wifisetup remove -ssid "Home"` |
| Change AP name and password | `wifisetup -ap edit -ssid "MyOmega" -encr psk2` |
| Inspect AP or radio | `wifisetup -ap info`, `wifi status`, `wifimanager status` |
| Stop Wi-Fi from UART | `wifi down`. Run `wifi up` to restore saved networks on Persistent. |
| Check versions | `onion os version` or `oupgrade -v` |
| Time zone | `onion time list`, `onion time get` or `onion time set Asia/Ho_Chi_Minh` |
| Check Ethernet | `onion ethernet check` |
| Check GPIO and pin mux | `gpioctl get 14`, `fast-gpio read 14`, `omega2-ctrl gpiomux get` |
| PWM on GPIO18 with the pwm0 mux set to pwm | `onion pwm 0 50 1000`, then `onion pwm 0 disable` |
| Check the console | `omega-web status`, `omega-web fingerprint`, `omega-web restart` |
| Troubleshoot | `cat /run/omega-web.log` and `cat /run/omega-wifi.log` |

GPIO19 is reserved for Arduino reset. Use Debian `apt` for packages. OpenWrt `uci`, `ubus`, `opkg` and flash upgrades are not part of Debian. See [hardware commands](peripherals.md) for the native equivalents.

## Update a Persistent card

This application update keeps the current SD partitions, U-Boot, kernel, passwords, host keys and Wi-Fi profiles. Use it on a stock v0.3.0 or v0.4.1 Persistent card with 32 MiB free. Save open work first. Updating the console closes web sessions, including Terminal. The installer checks the existing version and refuses to overwrite unfamiliar application files. It installs four Debian Python packages if absent. It backs up the files it replaces under `/var/backups/omegapi/`. The installer restores them if the new console fails to start.

1. In the [v0.4.2 release](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.4.2), download **OmegaPI-console.tar.xz** and **SHA256SUMS**. In the download folder on your computer, verify the archive and copy it over the board’s Wi-Fi.

   ```sh
   grep '  OmegaPI-console.tar.xz$' SHA256SUMS | shasum -a 256 -c -
   scp OmegaPI-console.tar.xz root@192.168.3.1:/root/
   ssh root@192.168.3.1
   ```

2. On the Omega, extract it in a fresh directory. Check compatibility before installing.

   ```sh
   cd "$(mktemp -d /root/console.XXXXXXXX)" &&
     tar -xJf /root/OmegaPI-console.tar.xz &&
     python3 -IB OmegaPI-console/install.py --check &&
     python3 -IB OmegaPI-console/install.py
   ```

3. Wait for `OMEGAPI-CONSOLE-INSTALLED`. Run `omega-web status` and [sign in](#sign-in). No reboot is required. If the AP is off, the console will start the next time the Omega starts its AP.
