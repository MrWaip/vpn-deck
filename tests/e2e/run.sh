#!/usr/bin/env bash
# End-to-end tests: real awg-quick / amneziawg-go / sing-box, real routing.
# Runs inside the builder image (holo-base + /binaries) as a privileged
# container; see infra/test-e2e.sh.
#
#   default netns ("deck")                netns srv ("internet")
#   wlan0 10.99.0.1/24 (home Wi-Fi)  <-->  s0 10.99.0.2/24 + 10.98.0.2/24
#         10.98.0.1/24 (hotspot)            lo 203.0.113.1  AWG server :51820
#                                           lo 203.0.113.2  VLESS server :8443 (tcp), :8444 (ws)
#                                           lo 198.51.100.1 echo server :8080
# Switching networks keeps the same wlan0 and swaps its address and gateway,
# as NetworkManager does on the Deck when you join another Wi-Fi.
set -euo pipefail

SRC="${SRC:-/src}"
WORK=/work
CFG=$WORK/e2e-configs
mkdir -p "$WORK" "$CFG"
tar -C "$SRC" --exclude=node_modules --exclude=.git --exclude=out -cf - . | tar -C "$WORK" -xf -
cp /binaries/* "$WORK/bin/"
export PATH="$WORK/bin:$PATH"

# ── topology ────────────────────────────────────────────────────────
ip netns add srv
ip link add wlan0 type veth peer name s0 netns srv
ip addr add 10.99.0.1/24 dev wlan0 && ip link set wlan0 up
ip -n srv addr add 10.99.0.2/24 dev s0
ip -n srv addr add 10.98.0.2/24 dev s0
ip -n srv link set s0 up
ip -n srv link set lo up
# Keep 10.99.0.254 when the "old router" 10.99.0.2 is removed (switch_router).
ip netns exec srv sysctl -qw net.ipv4.conf.all.promote_secondaries=1 net.ipv4.conf.s0.promote_secondaries=1
for a in 203.0.113.1 203.0.113.2 198.51.100.1; do ip -n srv addr add "$a/32" dev lo; done
# Like a real server, answer from the address the client connected to;
# otherwise WireGuard roams the endpoint to the on-link 10.9x.0.2.
ip -n srv route replace 10.99.0.0/24 dev s0 src 203.0.113.1
ip -n srv route replace 10.98.0.0/24 dev s0 src 203.0.113.1
ip route del default 2>/dev/null || true
ip route add default via 10.99.0.2 dev wlan0 metric 100
echo "203.0.113.2 vless.test" >> /etc/hosts

# ── AWG server ──────────────────────────────────────────────────────
SRV_KEY=$(awg genkey); SRV_PUB=$(echo "$SRV_KEY" | awg pubkey)
CLI_KEY=$(awg genkey); CLI_PUB=$(echo "$CLI_KEY" | awg pubkey)
OBFS="Jc = 4
Jmin = 40
Jmax = 70
S1 = 15
S2 = 25
H1 = 1111111
H2 = 2222222
H3 = 3333333
H4 = 4444444"
cat > "$CFG/srv.conf" <<CONF
[Interface]
PrivateKey = $SRV_KEY
ListenPort = 51820
$OBFS

[Peer]
PublicKey = $CLI_PUB
AllowedIPs = 10.66.66.2/32
CONF
ip netns exec srv amneziawg-go awg-srv
ip netns exec srv awg setconf awg-srv "$CFG/srv.conf"
ip -n srv addr add 10.66.66.1/24 dev awg-srv && ip -n srv link set awg-srv up

client_conf() {  # $1 = AllowedIPs
	cat <<CONF
[Interface]
PrivateKey = $CLI_KEY
Address = 10.66.66.2/32
MTU = 1280
$OBFS

[Peer]
PublicKey = $SRV_PUB
Endpoint = 203.0.113.1:51820
AllowedIPs = $1
PersistentKeepalive = 5
CONF
}
client_conf "0.0.0.0/0" > "$CFG/full.conf"
client_conf "10.66.66.0/24, 203.0.113.0/24" > "$CFG/split.conf"

# ── VLESS + Hysteria2 server (sing-box) ─────────────────────────────
UUID=$(sing-box generate uuid)
HY2_PASS="hy2-e2e-secret"
HY2_OBFS="hy2-obfs-key"
sing-box generate tls-keypair hy2.test > "$CFG/hy2-tls.txt"
awk '/BEGIN PRIVATE KEY/,/END PRIVATE KEY/' "$CFG/hy2-tls.txt" > "$CFG/hy2.key"
awk '/BEGIN CERTIFICATE/,/END CERTIFICATE/' "$CFG/hy2-tls.txt" > "$CFG/hy2.crt"
cat > "$CFG/vless-server.json" <<JSON
{
  "log": {"level": "warn"},
  "inbounds": [
    {"type": "vless", "listen": "203.0.113.2", "listen_port": 8443, "users": [{"uuid": "$UUID"}]},
    {"type": "vless", "listen": "203.0.113.2", "listen_port": 8444, "users": [{"uuid": "$UUID"}],
     "transport": {"type": "ws", "path": "/ws", "max_early_data": 2048,
                   "early_data_header_name": "Sec-WebSocket-Protocol"}},
    {"type": "hysteria2", "listen": "203.0.113.2", "listen_port": 8446,
     "users": [{"password": "$HY2_PASS"}],
     "obfs": {"type": "salamander", "password": "$HY2_OBFS"},
     "tls": {"enabled": true, "certificate_path": "$CFG/hy2.crt", "key_path": "$CFG/hy2.key"}}
  ],
  "outbounds": [{"type": "direct"}]
}
JSON
ip netns exec srv sing-box run -c "$CFG/vless-server.json" > "$CFG/vless-server.log" 2>&1 &
echo "vless://$UUID@vless.test:8443?type=tcp&security=none#tcp" > "$CFG/vless-tcp.txt"
echo "vless://$UUID@203.0.113.2:8444?type=ws&path=%2Fws%3Fed%3D2048&security=none#ws" > "$CFG/vless-ws.txt"
echo "hy2://$HY2_PASS@vless.test:8446/?sni=hy2.test&insecure=1&obfs=salamander&obfs-password=$HY2_OBFS#Hysteria2" > "$CFG/hysteria2.txt"

# v2ray subscription (base64 list of links), served like a panel would.
mkdir -p "$CFG/sub"
printf '%s\n%s\n' "$(sed 's/#.*/#Amsterdam TCP/' "$CFG/vless-tcp.txt")" "$(sed 's/#.*/#Frankfurt WS/' "$CFG/vless-ws.txt")" \
	| base64 -w0 > "$CFG/sub/s"
echo "http://198.51.100.1:8081/s" > "$CFG/subscription.txt"

# Delayed TCP relay (250ms) + bad-UUID link on an open port for real VLESS ping E2E.
ip netns exec srv python3 -c '
import socket, threading, time
def pipe(src, dst):
    try:
        while data := src.recv(65536):
            dst.sendall(data)
    except OSError:
        pass
    finally:
        for s in (src, dst):
            try: s.close()
            except OSError: pass
def handle(c):
    time.sleep(0.25)
    u = socket.create_connection(("203.0.113.2", 8443), timeout=5)
    threading.Thread(target=pipe, args=(c, u), daemon=True).start()
    pipe(u, c)
srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("203.0.113.2", 8445))
srv.listen(32)
while True:
    c, _ = srv.accept()
    threading.Thread(target=handle, args=(c,), daemon=True).start()
' >/dev/null 2>&1 &

FAST_LINK="vless://$UUID@203.0.113.2:8443?type=tcp&security=none#Fast TCP"
HY2_LINK="hy2://$HY2_PASS@203.0.113.2:8446/?sni=hy2.test&insecure=1&obfs=salamander&obfs-password=$HY2_OBFS#Fast HY2"
SLOW_LINK="vless://$UUID@203.0.113.2:8445?type=tcp&security=none#Slow TCP"
BAD_UUID_LINK="vless://00000000-0000-0000-0000-000000000000@203.0.113.2:8443?type=tcp&security=none#Bad UUID"
DEAD_LINK="vless://$UUID@203.0.113.2:8449?type=tcp&security=none#Dead Port"
printf '%s\n%s\n%s\n%s\n%s\n' "$SLOW_LINK" "$BAD_UUID_LINK" "$DEAD_LINK" "$FAST_LINK" "$HY2_LINK" \
	| base64 -w0 > "$CFG/sub/ping"
echo "http://198.51.100.1:8081/ping" > "$CFG/subscription-ping.txt"

ip netns exec srv python3 -m http.server --bind 198.51.100.1 --directory "$CFG/sub" 8081 >/dev/null 2>&1 &

ip netns exec srv python3 "$WORK/tests/e2e/echo_server.py" 198.51.100.1 8080 &
sleep 1

cd "$WORK"
E2E_CONFIGS="$CFG" python3 -m unittest -v tests.e2e.scenarios
