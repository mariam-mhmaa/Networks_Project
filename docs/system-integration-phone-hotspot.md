# Batch 5K phone-hotspot migration

The Windows-hotspot results are retained in the [distributed acceptance report](system-integration-distributed-acceptance.md). The migration adds a new evidence set under `build/batch5k-phone-migration-20261223-113631Z/`. It preserves verified runs on the former network and records which tests ran on each network.

## Windows-hotspot shutdown

- The last batch had six produced and inspected parts, four PASS and two FAIL, with zero unresolved parts, no queued reservations, no active benchmark and a released operator lease.
- The old gateway stopped gracefully. Fresh physical queries confirmed A in Production mode over COM3 and B reachable over custom TCP, both Idle with closed scopes. The gateway had marked A stale after an idle reboot. The independent post-shutdown read identified A's new boot and verified its scope.
- The stopped production database passed `PRAGMA integrity_check`. The phone-hotspot session opens a verified copy of that ledger. The original remains with the Windows-hotspot session.
- Both old Mosquitto processes logged normal termination. The old private packet capture closed cleanly. It contains 947,939 packets across `Local Area Connection* 10` and Npcap loopback. The capture and ledger SHA-256 values are in `old-original-capture-and-ledger-sha256.json`.
- The accepted 216-cell benchmark archive and inspection-carrier archive match their previous SHA-256 values. See `prior-accepted-archives.json`.

## Phone-hotspot network verification

| Role | Verified endpoint or setting |
| --- | --- |
| Mariam's iPhone | Router `172.20.10.1`, WPA2-Personal, 2.4 GHz channel 1 |
| Gateway Windows laptop | DHCP `172.20.10.3/28`, adapter `Wi-Fi`, Public network profile |
| Mariam's separate Windows laptop | `172.20.10.11`, verified by the source of the HTTP probe |
| Production broker | `172.20.10.3:1883`, existing production authentication and ACL |
| Benchmark broker | `172.20.10.3:1884`, separate listener and existing isolation |

The gateway reached `www.microsoft.com:443` on its `Wi-Fi` interface. Mariam reported opening the same public site in Chrome on the second laptop. The independent local HTTP test returned 200 to `172.20.10.11` on gateway port `8080`. See `gateway-wifi-and-internet.json`, `remote-browser-internet.json` and `phone-peer.jsonl`. The existing role and broker-isolation check passed all 11 cases on the new broker addresses. This broker check ran on the gateway. Direct authenticated MQTT exercised from the second laptop is a separate acceptance case.

Both laptop addresses are assigned by DHCP. If the gateway's address changes, repeat the separate-PC reachability test and update both Mosquitto bindings, the gateway listener, remote browser and MQTT commands, and A's compiled benchmark broker address. Discover A's benchmark and B's inspection DHCP addresses after changing the network.

## Firmware before migration

Read-only backups matched the previous application artifacts and the physical partition tables byte for byte. The application offset is `0x10000` with a 1 MiB slot on each board. Both partition-table images have SHA-256 `7f00b6c042a89b15b0cac534f82ed988caf29278ff5700b0c511eb1b5bb7c820`.

| Board | USB port and MAC | Previous application | Build source |
| --- | --- | --- | --- |
| A | `COM3`, `78:42:1c:a2:df:b4` | 798,640 bytes, `d70719de7bdae56809d7211612eb96aa9cfc1ac9668c2b56086fde13d5a067ea` | `376df13370d8f9c1081b8936aeb52d77695a2b39`, ESP-IDF v6.1 |
| B | `COM5`, `c0:cd:d6:ce:50:38` | 811,840 bytes, `48198348645bbe5ee812bdfde9686eb93ec37df1ee5aa837de1861fff6aac2db` | `2481eb4fa8ff23b6271b9a36da6b249fd80b4f31`, ESP-IDF v6.1.1 |

B's readback failed at 460800 and 230400 baud, then completed at 115200 baud. Both failed logs and the successful provenance remain in the migration directory. The station Wi‑Fi settings are compiled in and applied at startup, so reprovisioning uses the original source snapshots plus the minimum private Kconfig changes. A additionally requires the new benchmark MQTT IPv4 address. The field remains on port 1884. The configuration, firmware binaries and flash readbacks contain private provisioning data and stay in the restricted directory.

The new capture records lab ports on `Wi-Fi` and broker ports on Npcap loopback. Use `ip.addr == 172.20.10.11 && tcp.port == 8080` to find actual remote HTTP/WebSocket traffic. Exclude MQTT CONNECT frames when preparing shareable packet evidence.
