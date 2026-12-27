#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Shared application payload for a fresh image and an in-place update.
set -euo pipefail
cd /work
dest=$1
test -d "$dest"
web=build/Onion-Console/omegapi/dist
wifi=build/wifi-manager/omegapi
test -s "$web/public/source.tar.gz"
test -s "$wifi/wifi_setup.py"
bin="$dest/usr/local/sbin"
lib="$dest/usr/local/lib/omegapi-web"
site="$dest/usr/lib/python3/dist-packages"
install -d "$bin" "$site" "$lib/public" "$dest/etc/pam.d" "$dest/usr/share/doc/omegapi"
install -m755 src/omega.py "$site/omegapi_hw.py"
install -m755 src/omega-ssh "$bin/omega-ssh"
install -m644 src/{omega_network,omega_docks,onionGpio}.py "$site/"
for name in expled power-dock gpioIrq; do ln -s omega "$bin/$name"; done
install -m755 src/onion.py "$bin/onion"
install -m755 src/serial_tools.py "$bin/omega-serial"
install -m755 src/omega_compat.py "$bin/omega-compat"
for name in uci ubus console-install-tool block urlencode urldecode iwinfo; do ln -s omega-compat "$bin/$name"; done
mipsel-linux-gnu-gcc -Wall -Werror -Os -s -o "$bin/omega-camera" src/omega-camera.c
mipsel-linux-gnu-gcc -Wall -Werror -Os -s -o "$bin/omega-softpwm" src/omega-softpwm.c
install -m755 "$web/omega-web" "$bin/omega-web"
install -m755 "$wifi/wifi_setup.py" "$bin/wifisetup"
for name in wifi wifimanager wifi-manager; do ln -s wifisetup "$bin/$name"; done
for name in oupgrade onion-console; do ln -s onion "$bin/$name"; done
install -m644 "$web/omegapi.pam" "$dest/etc/pam.d/omegapi"
install -m644 "$web"/{VERSION,assets.json,device.py,workspace.py,server.py} "$lib/"
install -m644 "$web"/public/* "$lib/public/"
install -m644 build/wifi-manager/LICENSE "$dest/usr/share/doc/omegapi/COPYING.wifi-manager"
install -m644 build/Onion-Console/LICENSE "$dest/usr/share/doc/omegapi/COPYING.console"
install -m644 scripts/{console,wifi-manager}.commit "$dest/usr/share/doc/omegapi/"
bash scripts/build-expansion.sh "$dest"
