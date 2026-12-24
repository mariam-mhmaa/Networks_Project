# Batch 5K final network and separate-laptop acceptance

This report covers the last network migration and the acceptance run from the separate operator laptop on 23 December 2026 (UTC). Earlier topologies stay in the [Windows-hotspot report](system-integration-distributed-acceptance.md) and the [first phone-hotspot report](system-integration-phone-hotspot.md). Evidence is in `build/batch5k-roaa-20261223-222024Z/` on the gateway laptop. Files under `private/` hold provisioning data and the original capture and must not be shared.

## Network

| Role | Endpoint |
| --- | --- |
| Access point | Phone hotspot `roaa`, 2.4 GHz channel 6, WPA2-Personal |
| Gateway laptop | `172.20.10.2`: dashboard 8080, production broker 1883, benchmark broker 1884 |
| Operator laptop | `172.20.10.4` |
| ESP32 A | USB `COM3` in Production, Wi-Fi `172.20.10.7` in Benchmark |
| ESP32 B | `172.20.10.6:5001`, custom TCP |

### Three-client limit

The hotspot refused B with Wi-Fi reason 5 (`WIFI_REASON_ASSOC_TOOMANY`) while both laptops and a third device were connected. B joined after that device left. A then could not join while both laptops and B were connected, and joined 52 seconds after B was taken off the network. The observations fit a limit of three clients. The phone does not report its limit.

Production needs three clients because A uses USB. For Benchmark mode, a lab helper (`b-auto.py`) holds B in reset over `COM5` so that A can use its place, and releases B when the gateway leaves Benchmark mode. **B was therefore offline during the wireless pilots run from the operator laptop.** The [later retest](#follow-up-tests-on-24-december-2026) kept both boards online. The benchmarks address A only. B returns with a new boot ID, and the gateway requires an explicit "Confirm restarted B" before the next batch. No firmware or gateway source was changed for this.

The gateway laptop's own hotspot was started briefly during the migration and then abandoned at the operator's request. No client joined it. Both boards were written with their older images for that network and then restored to the `roaa` images.

## Firmware

Both images were rebuilt from the same source commits as before. Only Wi-Fi settings changed, plus the benchmark broker address in A. Writes were application-only at `0x10000` and verified by digest. Bootloader, partition table and NVS were not written.

| Board | Source, ESP-IDF | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| A | `376df13`, v6.1 | 798,624 | `2507fe2deab59b52b901a69676108816b67cbe936117e4621570a0f6d63b3cab` |
| B | `2481eb4`, v6.1.1 | 811,824 | `38c9ac3965610da2a3390f8c032b2e82bb5c81071beb5b74e5a5bda1c8ff03ae` |

## Production from the operator laptop's browser

An automated Edge browser on the operator laptop used the real dashboard. All batches had N=3 and K=-1 unless stated, with "Wait for space", and none left unresolved parts.

| Batch | Production / inspection | Capacity | Result | Observation |
| --- | --- | ---: | --- | --- |
| 31 | 100 / 250 ms | 1 | 4 PASS, 2 FAIL | Production waited for queue space in 5 of 32 active samples |
| 32 | 250 / 100 ms | 1 | 4 PASS, 2 FAIL | No waiting samples; queue empty in 29 of 31 |
| 33 | 550 / 2400 ms, then 750 / 3500 ms with N=4, K=-2 | 2 | 4 PASS, 2 FAIL | Paused, reconfigured and resumed; mode change disabled while running |
| 34 | 150 / 280 ms | 1 | 1 PASS, 1 FAIL | After Benchmark mode and B's confirmed restart |

Batches 31 and 32 complete the capacity-one bottleneck reversal that earlier attempts missed. Batch 30 came from a first run that was interrupted after one completed batch.

## Benchmark pilots from the operator laptop

Each pilot used 16 messages of 16 bytes at 10 messages/s. These short pilots check that the remote path works. They do not replace the accepted 216-cell campaign and are not a basis for ranking protocols.

| Profile | On time | RTT samples | Mean RTT | Run |
| --- | ---: | ---: | ---: | --- |
| USB serial | 16/16 | 16 | 9.0 ms | `run-22a6b46b454ce4e2e0f389d5` |
| TCP, attempt 1 | **failed, 0/16** | 0 | none | `run-4aecac949c99f79ff4b0f7fb` |
| TCP, attempt 2 | **failed, 0/16** | 0 | none | `run-92b40089f7f19c8a5ea17a69` |
| TCP, attempt 3 | 16/16 | 16 | 37.0 ms | `run-000044e98579a72e2b7c0710` |
| TCP, attempt 4 | 16/16 | 16 | 20.9 ms | `run-98095a55c91b66b7b5d7bec9` |
| TCP, attempt 5 | 16/16 | 16 | 57.4 ms | `run-461fb03b4c78eab54dcb28cc` |
| UDP | 15/16 | 15 | 68.1 ms | `run-ae459cfe703ffc9b544b16ec` |
| MQTT QoS 0 | 15/16 | 16 | 131.1 ms | `run-d05c8d979beb3731ccf79971` |
| MQTT QoS 1 | 15/16 | 16 | 138.1 ms | `run-6af0a9b626dca80429a29a9c` |
| Modbus TCP | 12/16 | 13 | 99.2 ms | `run-8d20a96ca68903adecdb7cd2` |
| TCP, standard faults | 11/16 | 11 | 52.0 ms | `run-d65a627bc257ef6ebaffc68f` |

The fault preset executed all four faults, with one missing and one duplicate record and a mean recovery of 0.29 s.

**TCP connection failures.** Both failed attempts timed out while connecting, within 5 seconds of A joining the hotspot. In attempt 1, A did not answer SYN frames 66013 and 66239. In attempt 2, A's SYN-ACK reached the gateway (frame 76835, checksum valid) and was retransmitted, but the gateway never acknowledged it. Attempts 3 to 5 began about 50 seconds after A joined. Other connections made within 5 seconds had succeeded, so early connection is a likely factor and not a proven cause. For demonstrations, wait about a minute after A joins.

## Authenticated MQTT from the operator laptop

| Check | Result |
| --- | --- |
| Browser holds control while MQTT asks for it | Refused, 409 |
| Anonymous client, wrong password | Refused, CONNACK 5 for each |
| Malformed command | Rejected, 400 |
| Command for a previous gateway session | Rejected, 409 `GATEWAY_RESTARTED` |
| Operator command published with the station role | Broker log: `Denied PUBLISH`; the gateway never registered it |
| Authorized Start after the browser released control | Received, accepted and completed; Batch 35, 1 PASS, 1 FAIL |
| Same command ID sent again | Original result returned and no second batch |

The first MQTT attempt stopped because the test script compared the refused message's name incorrectly. The gateway had answered correctly. The script was corrected and the full sequence was run again.

## Packet references

Frame numbers refer to `private/joint-original.pcapng`, SHA-256 `f620034568180285d1ef412820d0aed21d389e1986848b42703156b09fe7b40c`. MQTT CONNECT frames contain credentials, so do not include them in a shared extract.

| Event | Frames |
| --- | --- |
| Operator browser WebSocket; Start for Batches 31, 32, 33 | 54922; 55062, 56257, 57466 |
| Pause, configure, resume | 57823, 58371, 58483 |
| Enter Benchmark, return to Production, confirm B | 63067, 70106, 70986 |
| MQTT control refused | 127454, 127466 |
| Anonymous and wrong-password CONNACK | 128698, 128709 |
| Malformed, stale and denied commands | 128722, 128727, 128756 |
| Authorized Start, acknowledgement, result | 128863, 128865, 128901 |
| Repeated Start, acknowledgement, result | 128926, 128947, 128958 |

## Follow-up tests on 24 December 2026

Both tests used the same firmware, gateway session and hotspot. The operator laptop was off the hotspot, so A and B could both connect. Commands came from the gateway laptop. Times are UTC.

### Wireless benchmark with B online

Each profile sent 200 messages of 16 bytes at 10 messages/s. B kept one boot ID, the gateway reported it connected in all 175 samples, and it answered 156 of 175 pings with never more than one miss in a row.

| Profile | On time | Mean RTT | P95 RTT |
| --- | ---: | ---: | ---: |
| USB serial | 200/200 | 8.9 ms | 10.2 ms |
| TCP | 200/200 | 32.8 ms | 101.4 ms |
| UDP | 200/200 | 46.7 ms | 110.3 ms |
| MQTT QoS 0 | 199/200 | 119.1 ms | 181.0 ms |
| MQTT QoS 1 | 175/200 | 140.5 ms | 308.0 ms |
| Modbus TCP | 194/200 | 51.8 ms | 115.1 ms |

Modbus left 5 requests unsent. No profile lost a message. TCP started more than 60 seconds after A joined. These are single runs and do not replace the 216-run campaign.

### J10: B alone loses Wi-Fi

B was powered from a second laptop with its Wi-Fi off and carried out of hotspot range during Batch 36 (40 parts, 1,000/5,000 ms, N=3, K=-1, capacity 2). The phone and the gateway laptop stayed in place.

| Time | Observation |
| --- | --- |
| 00:08:30 | B unreachable while inspecting part 152. The gateway entered Fault: `B disconnected or heartbeat became stale` |
| 00:08:33 | Part 152 marked unresolved. Parts 153 and 154 stayed queued and no new work was sent |
| 00:10:04 | B connected again with the same boot ID, `68a67137312da15138e19dddafb36e14`. The gateway stayed in Fault |
| 00:11:41 | "Check saved results" recovered part 152 as PASS under its original job ID, with one request attempt |
| 00:11:45 | "Continue remaining parts" resumed the same batch |
| 00:13:48 | Batch complete: 40 inspected, 27 PASS, 13 FAIL |

A stayed connected throughout. The hotspot missed one of 825 pings. All 40 parts (IDs 137–176) have one inspection job each, and every verdict matches B's rule. B's serial log was not recorded because it was away from the gateway laptop, so the same-boot evidence is the boot ID in its messages.

### J10: idle disconnection

The same method was repeated with no batch running, on the same boot of B.

| Time | Observation |
| --- | --- |
| 00:19:09 | B unreachable. One second later the gateway reported B disconnected and not ready. It stayed Idle, with no Fault |
| 00:20:16 | B connected again with the same boot ID and the gateway became ready without operator action |
| 00:21:49 | A second, one-second loss of connection, which also cleared by itself |
| 00:21:55 | Batch 37 started: 6 parts, 500/1,000 ms, N=4, K=-2, capacity 2 |
| 00:22:03 | Batch complete: 4 PASS, 2 FAIL, all matching the rule (IDs 177–182) |

Evidence for both cases and the benchmark is in `final/`: `j10-000357.jsonl`, `j10-final-status.json`, `j10-idle-001721.jsonl`, `j10-idle-final-status.json` and `b-online-000331.json`. The latest ledger copy is `ledger-after-j10-idle.sqlite3` (4,461 events, integrity check passed).

## Final state and remaining limits

The 23 December run ended in Production Idle with both stations ready, no open work and no controlling operator. The final ledger backup passed its integrity check (3,549 events, SHA-256 `0cd559878b40076c44e0452aa18ab2c9bcff9e3b064c7d8d1f4ac9b8883eebfd`). The accepted campaign and inspection archives still match their recorded checksums.

- **J10 passed on 24 December** for both an accepted job and an idle station. See the follow-up tests above.
- The capacity Fault and Stop (Batch 18) and the operator Wi-Fi loss (Batch 19) were shown from the separate laptop on the Windows hotspot. They were not repeated here.
- A second-laptop screenshot of the stale screen during the Wi-Fi loss was not captured.
