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
iwinfo ra0 info | grep -F "ESSID: \"$ssid\""
ubus call iwinfo info '{"device":"ra0"}' | grep -F '"mode": "Master"'
avahi-daemon --check
grep -ixF "$ssid.local" /run/omegapi/mdns
ip -br addr show dev ap0 | grep -F '192.168.3.1/24'
ubus call network.interface.wlan status | grep -F '"address": "192.168.3.1"'
ubus call network.device status '{"name":"ra0"}' | grep -F '"device": "ap0"'
ubus call network.interface dump | grep -F '"interface": "wwan"'
ubus call onion wifi-setup '{"command":"info","params":{"ap":true}}' | grep -F "$ssid"
uci get 'wireless.@wifi-iface[0].ssid' | grep -Fx "$ssid"
test "$(ss -H -ltn 'sport = :22' | awk '{print $4}')" = 192.168.3.1:22
nft list table ip omegapi_ssh | grep -F 'iifname != "ap0" drop'
omega-web status || { cat /run/omega-web.log; exit 1; }
omega-web fingerprint | grep -qi sha256
onion -j doctor | python3 -c 'import json,sys; r=json.load(sys.stdin); assert r["ap"] and r["web"] and r["ssh"] and not r["station"]'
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
# This VM has no external NIC. Only the virtual radios are connected.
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
test ! -f /run/omegapi/mdns
if avahi-daemon --check; then exit 1; fi
echo SHARING-TEST
# A third hwsim radio supplies a private, isolated router and DNS service.
ip netns add router
iw phy phy2 set netns name router
ip netns exec router ip link set lo up
ip netns exec router ip link set wlan2 name uplink
cat >/tmp/upstream.conf <<'UPSTREAM'
interface=uplink
driver=nl80211
ssid=OmegaPI-upstream
hw_mode=g
channel=8
wpa=2
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
wpa_passphrase=test-upstream
UPSTREAM
ip netns exec router hostapd -B /tmp/upstream.conf
ip netns exec router ip addr add 192.0.2.1/24 dev uplink
ip netns exec router ip addr add 198.51.100.1/32 dev lo
ip netns exec router dnsmasq --conf-file=/dev/null --interface=uplink --bind-interfaces \
    --no-resolv --address=/router.example/198.51.100.1 --pid-file=/tmp/upstream.pid \
    --dhcp-range=192.0.2.10,192.0.2.19,255.255.255.0,1h --dhcp-leasefile=/tmp/upstream.leases
printf '%s\n' test-upstream | omega wifi connect OmegaPI-upstream --password-stdin
ip -4 route show default dev wlan0 | grep -F 192.0.2.1
# This source only exists inside the simulated upstream network. The
# production daemon is a client and has no server or command UDP listener.
ip netns exec router chronyd -x -4 'local stratum 4' 'bindaddress 192.0.2.1' \
    'allow 192.0.2.0/24' 'pidfile /run/chrony/simulated.pid' \
    'cmdport 0' 'bindcmdaddress /run/chrony/simulated.sock'
chronyc -n add server 192.0.2.1 iburst minpoll 2 maxpoll 4
chronyc -n waitsync 30 0 0 2
onion -j time sync | grep -F '"synchronized": true'
onion -j time status | grep -F '"synchronized": true'
chronyc -n delete 192.0.2.1
kill "$(cat /run/chrony/simulated.pid)"
echo CLOCK-PASS
ubus call network.interface.wwan status | grep -F '"address": "192.0.2.'
printf '%s\n' test-downstream | omega wifi ap OmegaPI-downstream --password-stdin --address 192.168.9.1
iw dev ap0 info | grep -F 'channel 8 '
ubus call iwinfo info '{"device":"apcli0"}' | grep -F '"channel": 8'
iwinfo apcli0 info | grep -F 'ESSID: "OmegaPI-upstream"'
test -f /run/omegapi/sharing.json
omega-web status
mkdir -p /etc/netns/peer
echo 'nameserver 192.168.9.1' >/etc/netns/peer/resolv.conf
test "$(ss -H -ltn 'sport = :22' | awk '{print $4}')" = 192.168.9.1:22
nft list table ip omegapi_ssh | grep -F '192.168.9.1'
openssl x509 -in /etc/omegapi-web/cert.pem -noout -checkip 192.168.9.1 | grep -F 'does match certificate'
printf '%s\n' test-downstream | ip netns exec peer python3 /tmp/peer.py wifi connect OmegaPI-downstream --password-stdin
ip netns exec peer ip -4 route show default dev wlan0 | grep -F 192.168.9.1
ip netns exec peer wget --ca-certificate=/etc/omegapi-web/cert.pem -T 20 -qO- https://192.168.9.1/OnionOS/ | grep -F 'OmegaPI Console'
ip netns exec peer ping -c 2 -W 5 198.51.100.1
ip netns exec peer getent ahostsv4 router.example | grep -F 198.51.100.1
nft list table ip omegapi_share | grep -E 'counter packets [1-9][0-9]* bytes [0-9]+ masquerade'
# One end represents the external Ethernet port. A fourth namespace acts
# as a wired client behind the Omega, then as the upstream wired router.
ip netns add wired
mkdir -p /etc/netns/wired
touch /etc/netns/wired/resolv.conf
ip link add lan0 type veth peer name wire
ip link set wire netns wired
ip netns exec wired ip link set lo up
ip netns exec wired ip link set wire up
onion -t ethernet host
ip netns exec wired dhclient -4 -1 -pf /tmp/wired-host.pid -lf /tmp/wired-host.leases wire
ip netns exec wired ip -br -4 addr show dev wire | grep -E '192\.168\.100\.1([0-4][0-9]|50)/24'
test -z "$(ip netns exec wired ip -4 route show default)"
ip netns exec wired ping -c 1 -W 4 192.168.100.1
ip netns exec wired dhclient -4 -r -pf /tmp/wired-host.pid -lf /tmp/wired-host.leases wire
onion ethernet off
ip netns exec wired ip link set wire up
onion ethernet bridge
ip netns exec wired dhclient -4 -1 -pf /tmp/wired-peer.pid -lf /tmp/wired-peer.leases wire
ip netns exec wired ip -4 route show default | grep -F '192.168.100.1'
ip netns exec wired ping -c 2 -W 4 198.51.100.1
ip netns exec peer ping -c 1 -W 4 198.51.100.1
ip netns exec wired dhclient -4 -r -pf /tmp/wired-peer.pid -lf /tmp/wired-peer.leases wire
onion ethernet off
ip netns exec peer ping -c 1 -W 4 198.51.100.1
ip netns exec peer python3 /tmp/peer.py wifi disconnect
omega wifi disconnect
test ! -f /run/omegapi/sharing.json
test "$(cat /proc/sys/net/ipv4/conf/wlan0/forwarding)" = 0
if nft list table ip omegapi_share 2>/dev/null; then exit 1; fi
ip netns exec wired ip link set wire up
ip netns exec wired ip addr add 192.0.2.1/24 dev wire
ip netns exec wired ip addr add 203.0.113.10/32 dev lo
ip netns exec wired dnsmasq --conf-file=/dev/null --interface=wire --bind-interfaces \
    --no-resolv --address=/wired.example/203.0.113.10 --pid-file=/tmp/wired-dns.pid \
    --dhcp-range=192.0.2.20,192.0.2.29,255.255.255.0,1h --dhcp-leasefile=/tmp/wired-dns.leases
onion ethernet client
onion -j ethernet check | grep -F '"mode": "client"'
ip -4 route show default dev lan0 | grep -F 192.0.2.1
ping -c 2 -W 4 203.0.113.10
onion ethernet off
test -z "$(ip -o -4 addr show dev lan0)"
printf '%s\n' test-wired | omega wifi ap OmegaPI-wired --password-stdin
onion ethernet router
printf '%s\n' test-wired | ip netns exec peer python3 /tmp/peer.py wifi connect OmegaPI-wired --password-stdin
ip netns exec peer ping -c 2 -W 4 203.0.113.10
echo 'nameserver 192.168.3.1' >/etc/netns/peer/resolv.conf
ip netns exec peer getent ahostsv4 wired.example | grep -F 203.0.113.10
ip netns exec peer python3 /tmp/peer.py wifi disconnect
onion ethernet off
omega wifi disconnect
test ! -f /run/omegapi/ethernet.json
test ! -f /run/omegapi/sharing.json
echo ETHERNET-PASS
echo RADIO-PASS
