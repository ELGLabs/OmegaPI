# OmegaPI Console

Connect to the Omega’s Wi-Fi and open **https://192.168.3.1/**. The apps run offline. This guide covers [v0.6.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.6.0). [Earlier versions](https://github.com/ELGLabs/OmegaPI/blob/v0.4.2/docs/console.md) use a different desktop.

<img src="images/console-desktop.webp" width="720" alt="English launcher with 20 local apps and the dock on the left">
<img src="images/console-mobile.webp" width="210" alt="Vietnamese launcher on a phone with the dock at the bottom">

These screenshots use a simulated Omega. Choose **VI** or **EN** in the header. Save open files before changing languages.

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

### Change the access point address

If your router also uses 192.168.3.0/24, choose an unused subnet. Under **Wi-Fi → Local access point**, change **Access point IP** to `192.168.9.1`, save and apply. You can also make this change from UART.

```sh
wifisetup --no-reload -ap edit -ip 192.168.9.1
wifi reload
```

Connect again, then use `ssh root@192.168.9.1` and **https://192.168.9.1/**. The new address gets a new HTTPS certificate. Compare `omega-web fingerprint` again. If you forget the address, check `ip -4 addr show dev ap0` from UART.

### If a phone reports a connection error

- For **Failed to fetch**, stay on the Omega Wi-Fi even if Android reports no Internet. Open the [console](https://192.168.3.1/OnionOS/) in Chrome and use **Retry connection**. Check whether a save or pin change took effect before repeating it.
- If local apps work but sites do not load, reconnect to renew the DHCP lease. Run `iw dev wlan0 link` over UART to check the upstream signal. On a custom board, check the 2.4 GHz antenna with power off.

## Apps

| App | What you can do |
| --- | --- |
| Terminal | Sign in at the Debian prompt. Use the normal Debian shell. Type `exit` when done. Closing the app ends the terminal. |
| Files & Editor | Work in `/root/OmegaPI`. Open up to eight tabs, compare two files in split view and load syntax highlighting on demand. Text limit 256 KiB. Transfer limit 1 MiB per file. Use SFTP for larger files. |
| Wi-Fi | Scan on both images. Save and prioritize routers on a Persistent card. Set the AP name, passphrase and preferred channel. **Apply changes** disconnects Wi-Fi, SSH and the web console. |
| GPIO Tool and PWM Control | Choose [your Dock](docks.md), select a contact and inspect its function. Confirm before driving a pin. PWM Control lists available switches and routed channels. |
| Arduino Dock | Use [the optional sketch](docks.md#arduino-dock-2) for ATmega pins, check UART availability, reset the ATmega328P or read its signature. The last two actions interrupt the sketch. Use [the CLI](peripherals.md#arduino-dock-2) for serial monitoring and programming. |
| System and Settings | Inspect storage, memory, uptime, [USB data mounts](peripherals.md#usb-data-drives), the Ethernet link and active and saved modes. Set the hostname and time zone, check OmegaPI releases or restart after confirming the hostname. |
| OLED Control, Relay Control and PWM Expansion | Choose the connected expansion and review the wiring before turning on an output. [Device instructions](expansions.md). |
| Sensor Monitor, Power Dock 2, 1-Wire and SparkFun Qwiic | Plot all four ADC channels, export CSV, check battery voltage, read a registered thermometer or sample an AMG8833 or BME280. |
| Webcam | Capture a USB MJPEG frame, preview live or save a sequence on a Persistent card. Preview and time-lapse stop when leaving the app. |
| GPS and Serial monitor | Read one GPS fix or a bounded UART sample. Only use a free port. |
| Calculator and Resistor Calculator | Work with integers and four-band resistor colours offline. |

**Manage apps** has two levels. Checkboxes hide shortcuts in this browser. **Remove** and **Install** change the available optional apps for the whole board. Bundled code stays on disk so apps can be restored offline. This [Onion Console port](https://github.com/ELGLabs/Onion-Console/tree/OmegaPI) follows the [OnionOS and legacy Console workflows](onion-0.3.4.md).

## Check the time

Choose **Settings → Check board clock**. The full image runs the Debian chrony client. **Waiting for a time source** means the clock has not synchronized. Connect a router with Internet access or configure a local time server in `/etc/chrony/sources.d/`. Changing the time zone only changes the displayed local time.

An older card updated with just the console can still show the board clock. It will report the time client as unavailable if the full image service is absent.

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
| Check versions | `onion os version`, `oupgrade -v` or `oupgrade -c` for an online check |
| Read addresses | `ubus call network.interface.wlan status` and `ubus call network.interface.wwan status` |
| Read the DNS name | `cat /run/omegapi/mdns` on full images with discovery running |
| Clock | `onion time status` or `onion time refresh` to resolve time sources again |
| Time zone | `onion time list`, `onion time get` or `onion time set Asia/Ho_Chi_Minh` |
| Check Ethernet | `onion ethernet check` |
| Check GPIO and pin mux | `gpioctl get 14`, `fast-gpio read 14`, `omega2-ctrl gpiomux get` |
| PWM on GPIO18 with the pwm0 mux set to pwm | `onion pwm 0 50 1000`, then `onion pwm 0 disable` |
| Check the console | `omega-web status`, `omega-web fingerprint`, [`console-install-tool --check`](onion-0.3.4.md#console-installation-commands) |
| Troubleshoot | `cat /run/omega-web.log` and `cat /run/omega-wifi.log` |

On Arduino Dock 2, GPIO19 is reserved for reset. For other carriers, see [the Dock pinouts](docks.md). Use Debian `apt` for packages. The [supported uci and ubus commands](onion-0.3.4.md#compatibility-commands) cover specific tasks from the Omega2 guide. See [hardware commands](peripherals.md) for the native equivalents.

## Update a Persistent card

**Testing a development build on a stock v0.6.0 card?** Use the console archive and checksums inside the **OmegaPI-boot-kit** artifact of the same successful GitHub Actions run. The newer installer recognizes v0.6.0 and skips a repeated install of the exact same payload. The public v0.6.0 download below is for older cards. Do not replace a custom card or its U-Boot to test a web update.

The v0.6.0 update supports stock v0.3.0, v0.4.1, v0.4.2 and v0.5.0 Persistent cards with 32 MiB free. It keeps the current SD partitions, U-Boot, kernel, passwords, SSH host keys and Wi-Fi profiles. Choose **GPIO Tool → Connected Dock** after signing in. Arduino Dock 2 is the default. [Additional pin mux groups](docks.md#change-a-group-of-pins) require the full v0.6.0 kernel. The app shows only functions the running kernel exposes. New base services such as mDNS, MQTT, chrony, cron and the USB data monitor come with the full image.

Save open work first. Updating closes web sessions, including Terminal. The installer checks the existing version and refuses to overwrite unfamiliar application files. It installs four Debian Python packages if absent. It backs up changed files under `/var/backups/omegapi/` and restores them if the new console fails to start.

1. Download [OmegaPI-console.tar.xz](https://github.com/ELGLabs/OmegaPI/releases/download/v0.6.0/OmegaPI-console.tar.xz) and [SHA256SUMS](https://github.com/ELGLabs/OmegaPI/releases/download/v0.6.0/SHA256SUMS) to the same folder. In this folder, verify the archive and copy it over the board’s Wi-Fi.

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

### Undo a development console update

Keep the original extracted **development** bundle on the card. After the first upgrade with this installer, you can return to the previous web and command-line files. Save your work and use SSH or UART. In the same directory as step 2, run the first command to preview the change.

```sh
python3 -IB OmegaPI-console/install.py --rollback --check
```

If you see `OMEGAPI-CONSOLE-CHECK-OK`, run the following command to restore the previous application. Wait for `OMEGAPI-CONSOLE-RESTORED`.

```sh
python3 -IB OmegaPI-console/install.py --rollback
```

Each rollback uses the bundle you most recently installed. It checks the current files, command links and saved copies before stopping the web service. A mismatch stops the operation. Debian dependencies, documents, accounts and configuration remain in place. Older installers did not create a rollback record. Do not run the installer inside the web Terminal, which closes when the service restarts.

### Use the Mac updater

For a new development build, extract **OmegaPI-update.zip** from the **OmegaPI-boot-kit** Actions artifact. Check its SHA-256 against the run summary. Open the extracted folder, [read the short guide](update.md) and continue at step 2 below. For older builds use step 1.

1. [Download the helper](https://github.com/ELGLabs/OmegaPI/archive/refs/heads/main.zip) and extract it. Place `OmegaPI-console.tar.xz` and `SHA256SUMS` from the **same trusted build** beside **Update OmegaPI.command**. Use Python 3.9 or newer. The helper needs 48 MiB free on the card.
2. Join the Omega Wi-Fi. First connect with [SSH](install.md#first-boot) and compare the host key through UART. Close SSH. The updater refuses unknown or changed host keys.
3. Open **Update OmegaPI.command**. Choose **1** to check the card. Enter the board password only in OpenSSH. The check stages the verified archive temporarily and leaves the installed files and services alone.
4. Save open files, launch the helper again and choose **2**. Type `UPDATE` to continue. Wait for the success message, then sign back in. Keep the archive, checksum file and helper together. Choose **3** and type `RESTORE` to undo a development update that created a rollback record.

If you changed the access point address, run `python3 -IB scripts/console_update.py --folder . --address 192.168.9.1` from the helper folder, substituting your current address. On Linux or macOS, add `--check` to validate only the files on your computer. A checksum detects damaged downloads. Check the source of the build before running any installer.

### Development build checks

<img src="images/setup-phone-en.png" width="215" alt="Android setup guide with Wi-Fi, Dock and storage shortcuts">

[Phone walkthrough in Vietnamese](install.vi.md#dùng-web-trên-điện-thoại) · [Onion firmware equivalents](native.md)

Choose **Setup** to check the selected Dock, storage mode and Wi-Fi. **Finish setup** hides this shortcut. Reopen it in **Settings → Open setup guide** at any time. Selecting a Dock opens GPIO Tool and never drives a pin by itself.

If the saved app list is unreadable, the launcher opens with the bundled apps. Choose **Manage apps → Reset app list** to keep a copy of the old list and create a fresh one. Your documents stay in the workspace.

Open Wi-Fi to see the active channel, gateway and any subnet collision. If multiple routers have the same name, choose a specific BSSID in the router form. Leave the field empty to allow roaming. Under Settings, check the clock before choosing **Sync now**. The GPS app shows speed and course if the attached receiver provides them. These additions are on the development branch.

**Ready to apply** stays visible when you close and reopen Wi-Fi. When the Omega cannot join a saved router at boot, the local AP can still come up. Check the signal, password and 2.4 GHz channel, then apply again. If a saved UCI setting disables the whole radio, use UART to re-enable it before trying to restart Wi-Fi in the browser.
