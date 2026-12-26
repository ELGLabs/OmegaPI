#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Runs exclusively in a throwaway QEMU guest with mac80211_hwsim and -nic none.
set -eu
test -d /sys/module/mac80211_hwsim
test -e /sys/class/net/wlan1
umask 077
for i in $(seq 1 130); do test -s /run/omega-wifi-start && break; sleep 1; done
cat /run/omega-wifi.log
grep -qx ready /run/omega-wifi-start
ssid=$(awk -F: '{print "Omega-" toupper($5$6)}' /sys/class/net/wlan0/address)
iw dev ap0 info | grep -F "ssid $ssid"
ip -br addr show dev ap0 | grep -F '192.168.3.1/24'
test "$(ss -H -ltn 'sport = :22' | awk '{print $4}')" = 192.168.3.1:22
nft list table ip omegapi_ssh | grep -F 'iifname != "ap0" drop'
omega-web status || { cat /run/omega-web.log; exit 1; }
omega-web fingerprint | grep -qi sha256
test -s /etc/omegapi-web/cert.pem
test "$(stat -c %a /etc/omegapi-web/key.pem)" = 600
ss -H -ltn 'sport = :443' | grep -E '192[.]168[.]3[.]1(%ap0)?:443'
ip netns add peer
iw phy phy1 set netns name peer
ip netns exec peer ip link set lo up
ip netns exec peer ip link set wlan1 name wlan0
# Keep the station's service state separate in the disposable guest.
sed 's,/run/omegapi,/run/omega-peer,g' /usr/local/sbin/omega >/tmp/peer.py
printf '%s\n' 12345678 | ip netns exec peer python3 /tmp/peer.py wifi connect "$ssid" --password-stdin
ip netns exec peer ip -4 -br addr show dev wlan0 | grep -E '192\.168\.3\.1([0-4][0-9]|50)/24'
ip netns exec peer ping -c 2 -W 5 192.168.3.1
ip netns exec peer python3 /tmp/console-peer.py
# The guest pins its freshly generated host public key. No key is shipped.
awk '{print "192.168.3.1", $1, $2}' /etc/ssh/ssh_host_ed25519_key.pub >/run/peer-hosts
test "$(stat -c %a /etc/ssh/ssh_host_ed25519_key)" = 600
# Reproduce first boot via SSH after testing the mandatory serial change.
# This VM has no external NIC. Only the two virtual radios are connected.
printf '%s\n' 'root:onioneer' | chpasswd
passwd -e root >/dev/null
remote() {
    ip netns exec peer ssh -tt -o UserKnownHostsFile=/run/peer-hosts \
        -o StrictHostKeyChecking=yes -o ConnectTimeout=20 \
        -o PreferredAuthentications=password root@192.168.3.1 "$@"
}
echo SSH-SETUP
remote true || :
echo SSH-LOGIN
remote 'test "$(id -u)" = 0 && echo ACCESS-OK'
echo SSH-COMPLETE
ssh-keygen -q -t ed25519 -N '' -f /run/peer-id
mkdir -m700 -p /root/.ssh
cp /run/peer-id.pub /root/.ssh/authorized_keys
ip netns exec peer ssh -i /run/peer-id -o UserKnownHostsFile=/run/peer-hosts \
    -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=15 \
    root@192.168.3.1 'test "$(id -u)" = 0 && grep -q "^12\." /etc/debian_version'
ip netns exec peer python3 /tmp/peer.py wifi disconnect
echo AP-ROTATE
omega wifi passwd
echo AP-CHANGED
ip netns exec peer python3 /tmp/peer.py wifi connect "$ssid"
ip netns exec peer ping -c 1 -W 5 192.168.3.1
echo AP-RECONNECTED
ip netns exec peer python3 /tmp/peer.py wifi disconnect
omega wifi ap-stop
test ! -d /sys/class/net/ap0
test ! -f /run/omegapi/hostapd.conf
test ! -f /run/omega-peer/wpa_supplicant.conf
test ! -f /run/omegapi/sshd.pid
test -z "$(ss -H -ltn 'sport = :22')"
test ! -e /run/omegapi-web/ready
test -z "$(ss -H -ltn 'sport = :443')"
echo RADIO-PASS
