# ESP32 A phone-hotspot readiness diagnosis

The investigation started from integration checkpoint `04edcfd75f2f0e3acbb20800ff78e49d7cf5489d`. The migration ledger backup and original phone capture matched their recorded SHA-256 values. New evidence is under `build/batch5k-a-wireless-20261223-123956Z/`.

## Failure and root cause

The iPhone hotspot rejected A during association with Wi-Fi reason `5` (`WIFI_REASON_ASSOC_TOOMANY`). A initialized Wi-Fi successfully and repeatedly requested a connection. The startup trace recorded 11 reason-5 disconnects, without an association event, DHCP lease or MQTT TCP attempt. Espressif documents reason 5 as an access-point disconnection when it cannot handle its associated stations. Apple says hotspot capacity depends on the iPhone model and carrier. [ESP-IDF station reason codes](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/wifi-driver/station-scenarios.html#wi-fi-reason-code), [Apple Personal Hotspot guide](https://support.apple.com/en-euro/guide/iphone/iph45447ca6/ios).

| Check | Evidence |
| --- | --- |
| Compiled provisioning | The corrected A and B applications contain equal SSID and password bytes. A has Wi-Fi, the `a` MQTT device segment, host `172.20.10.3` and port `1884`. Only equivalence and settings metadata were recorded. |
| Hotspot and addressing | The gateway is `172.20.10.3/28` on the iPhone's WPA2-Personal 2.4 GHz hotspot. B previously joined at `172.20.10.5`; the separate operator laptop was verified at `172.20.10.11`. The prior and new failed captures showed no identifiable A DHCP or ARP traffic. A normal Windows capture cannot see every over-the-air exchange. |
| Broker and Windows Firewall | Mosquitto listened on `172.20.10.3:1884`. The effective Public-profile inbound TCP rule covered the exact executable. The benchmark broker accepted the gateway's anonymous lab client and subscriptions. No A MQTT connection reached it during the failure. |
| Application readiness | The gateway subscribed to its session's response and diagnostic topics, then published a `/probe`. A's firmware subscribes to `mct431/bench/v1/a/+/+/probe`, checks the QoS/session path and publishes `ready` on the matching diagnostic topic. In the failure it never reached that code. The prior smoke capture shows the probe in frame 23761. |

The no-flash reproduction confirmed the same readiness failure and restored A to Production. The temporary image added UART output only in A's existing Benchmark Wi-Fi startup, MQTT session setup and readiness response functions. It retained the effective Kconfig, application slot, partition table and all protocol timeouts. A's existing application was verified on the board against the saved backup before the diagnostic flash. B was left on its verified production image.

| A image | Size | SHA-256 |
| --- | ---: | --- |
| Preserved application | 798,624 bytes | `7ba97e99e9c92b4b9192fe1e6e1bc1f3ab88bd6da6bcf18167e678e26d33e577` |
| Temporary startup diagnostic | 799,600 bytes | `b225eb7455ee6303b6a0c9d96362a49f677c69cae13083948f89e078ef885e2e` |

Evidence includes `before-flash-readiness.json`, `diagnostic-image-uart.log`, `diagnostic-image-readiness.json`, `effective-benchmark-firewall.json` and the application-write verification logs. The hotspot needs enough slots for the gateway, remote laptop, B and A while Benchmark is active. No application timing adjustment is needed for an access-point capacity rejection.

## Recovery with one hotspot slot freed

A's original application was restored byte for byte and verified on COM3. The temporary diagnostic code remained in a local isolated build. The operator disconnected Mariam's laptop from the hotspot, and the restored A application then obtained `172.20.10.6`. The MAC matched the physical board. A opened TCP to port 1884, received CONNACK and SUBACK, and delivered its readiness reply on the correct session diagnostic topic. The new capture shows DHCP Discover/Request at frames 221–222, A announcing `172.20.10.6` at 226, the TCP handshake at 228–229, CONNACK and subscription exchange at 234 and 239–240, and probe/reply at 263/266. `restored-a-broker-dhcp-frames.tsv` records these packet references without authentication payloads.

| Restored A wireless smoke profile | Scheduled | On time | RTT samples | Mean RTT |
| --- | ---: | ---: | ---: | ---: |
| MQTT QoS 1 | 16 | 15 | 16 | 135.83 ms |
| TCP | 4 | 4 | 4 | 76.65 ms |
| UDP | 4 | 4 | 4 | 32.75 ms |
| MQTT QoS 0 | 4 | 3 | 4 | 212.23 ms |
| Modbus TCP | 4 | 3 | 4 | 214.76 ms |

All five responders returned valid records without transport or timing errors. QoS 1, QoS 0 and Modbus each recorded one response outside the configured deadline. These gateway-side smoke runs used the established engine and original timeouts. Their original CSV/manifest files are under `operator-offline-*`. Simultaneous four-device reachability requires a separate operator rejoin check while A is still in Benchmark mode.

After the rejoin check's observation window elapsed without a remote HTTP request, A returned to fresh Production Idle. The gateway restarted on the preserved ledger with the observed A endpoint and new gateway boot `GW-69ec3bdc2952491e98df2dfd93c16d52`. The gateway-side authenticated MQTT operator completed physical Batch 23 (`BATCH-GW-a8195a12467b4958a7710a91726a8b2a`), with two produced, two inspected, two PASS and zero unresolved. B retained boot `d6bd1ff82b8864a18ff0a461a0722a3d`. Both execution scopes ended closed. See `four-client-check.json` and `post-a-production-regression.json`.

Mariam's later rejoin was verified by the gateway and packet frames 1321/1324. Her first request reached the gateway after the temporary test page closed and correctly returned 404. Her separate browser then acquired the controlling lease and entered Benchmark mode from `172.20.10.11`. With both laptops on the hotspot, B connected and A at `172.20.10.6`, the first independent readiness attempt succeeded and reported diagnostic boot `cba81be5`. See `four-client-remote-gui-a.json`. This demonstrated that the four intended devices can coexist after clearing a hotspot slot. It did not establish the phone's exact maximum capacity.
