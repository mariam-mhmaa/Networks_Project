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

## First phone-provisioned build and physical outcome

| Board | New application size | SHA-256 | Configuration change |
| --- | ---: | --- | --- |
| A | 798,672 bytes | `5e603d689102fcc38ec801ecbe67e09f98281a6dc4e7b947bb794770cd89275b` | Wi-Fi network and password, benchmark broker host `172.20.10.3` |
| B | 811,888 bytes | `bb2070b3e76751611c3eafb4be670a0b3923f7d92d80aaf83e9b1dd97814bdb9` | Wi-Fi network and password |

Both builds use the prior source and ESP-IDF version listed above. The image checks compared effective Kconfig values and confirmed the new partition images match the physical layout exactly. Both application images fit the existing slot. The original SDK export stalled on tools for other chip targets. The verified rebuilds used the installed ESP32 Xtensa compiler, CMake and Ninja from the previous builds. The local provisioning form initially returned HTTP 403 to a browser submission. The corrected form passed same-origin validation and continued to reject cross-site requests. No credential extraction was needed.

Both boards passed application-only write verification at `0x10000`. A returned to fresh Idle over COM3 with a closed scope. Its wireless check timed out without an MQTT connection on port 1884. B's serial startup showed repeated Wi-Fi authentication attempts and disconnects without a DHCP address. The supplied settings were present in both images as entered. The first attempt therefore failed the station-network smoke gate. The new gateway was held offline and the physical acceptance runs are pending. The failed attempt, firmware provenance and logs are preserved, with firmware and provisioning under `private/first-phone-provisioning`.

## Corrected phone provisioning

The operator identified that the first attempt used the wrong hotspot password. Both corrected applications were rebuilt and verified after an application-only write. Their source checkpoints, target, partition images and application offsets match the first attempt. ESP32 B joined the iPhone hotspot at `172.20.10.5` and returned a real TCP heartbeat on port 5001 with boot ID `d6bd1ff82b8864a18ff0a461a0722a3d`, Idle, and a closed execution scope.

| Board | Corrected application size | SHA-256 |
| --- | ---: | --- |
| A | 798,624 bytes | `7ba97e99e9c92b4b9192fe1e6e1bc1f3ab88bd6da6bcf18167e678e26d33e577` |
| B | 811,840 bytes | `a4fc005c40d594903b9c3a13cf2d882632ad776d054b949d0cfb460fc7e6f95d` |

A confirmed the Benchmark mode change over COM3. Bench MQTT on port 1884 and nonce-checked UDP diagnostics did not observe A within the diagnostic windows. The corrected A and B images contain identical Wi-Fi settings, and A has its Wi-Fi responders and benchmark broker port enabled. A confirmed its return to Production and a fresh closed Idle scope. The full remote acceptance remains gated on verifying A's wireless endpoint and the new-network smoke tests.

## Remote smoke test and USB isolation

The gateway opened the preserved ledger on `172.20.10.3:8080` with boot `GW-feea2bf79e0a49bc9cdbac244bf428bf`. Both physical stations were ready and the authenticated production broker was connected. Mariam's browser at `172.20.10.11` acquired the lease and completed Batch 22 with two produced, two inspected, one PASS, one FAIL and zero unresolved. The durable report is `distributed-batches/BATCH-GW-55a6d391ef064e5291c3c4b33e10303d.json`.

The remote browser entered Benchmark mode, selected MQTT QoS 1 and started run `run-507df991bce7cf1030aafea1` at 16 bytes, 10 messages/s and 16 scheduled requests. The gateway connected to the separate broker and sent the responder readiness probe. A did not answer it. The run recorded one transport startup error, all 16 requests unsent and no RTT samples. The browser then returned both stations to fresh Production Idle on the same gateway boot.

A separate isolation run over actual USB serial, initiated through the gateway-local authenticated MQTT operator client, returned 16 of 16 on time with 8.23 ms mean RTT. It restored Production readiness on the same gateway boot. See `usb-isolation-result.json`, `usb-isolation-operator-records.jsonl` and `03-benchmark/run-9c41e2948b84a087cb9f0fd4/`. The first isolation invocation used the wrong logical operator ID, timed out before command admission and left the gateway Idle. The retry used the configured `OP-MQTT` identity.

For Wireshark annotation, filter `frame.number in {23150 23191 23520 23727 23761 24166}`. The trace shows the remote WebSocket upgrade, production start, Benchmark selection, benchmark start, unanswered probe on the separate broker and remote return to Production. `phone-smoke-frames.tsv` has UTC epoch timestamps and interface identifiers. The six-profile acceptance and remote authenticated MQTT acceptance remain pending at this checkpoint. J10 still lacks a verified way to disassociate B alone on the available hotspot.

The `smoke-checkpoint/` directory contains the fresh Production Idle state, a read-only SQLite backup that passed an integrity check, and checksums for the backup and original phone-hotspot capture. The gateway stayed available with both execution scopes closed. The reference baseline remains pending the wireless smoke gate and subsequent distributed acceptance on the phone network.

The subsequent [A startup diagnosis](system-integration-a-wireless-diagnosis.md) identified an access-point association capacity rejection before DHCP or MQTT. The remaining acceptance was completed on a different phone hotspot. See the [final network report](system-integration-final-network.md).
