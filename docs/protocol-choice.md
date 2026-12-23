# Protocol choice for each production task

This answers Milestone 2 item 5. Every figure comes from the team's own measurements:

- **Benchmark campaign:** 216 runs and 108,000 scheduled requests between the gateway and ESP32 A. The tables are in `results-package/tables/` inside `MCT431-physical-benchmark-results.zip`.
- **Inspection comparison:** 24 normal jobs for each protocol between the gateway and ESP32 B. See [inspection results](inspection-physical-results.md).

## Benchmark results, normal operation

Each row averages nine runs (three payload sizes, three repetitions). "On time" means a valid reply within the deadline, as a share of all scheduled requests.

| Protocol | Requested msg/s | On time | Mean RTT | P95 RTT | Jitter | Rate achieved | Goodput |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| USB serial | 10 | 100.0% | 17.7 ms | 18.6 ms | 0.6 ms | 10.0/s | 688 B/s |
| USB serial | 50 | 80.1% | 17.6 ms | 18.5 ms | 0.5 ms | 40.0/s | 3,004 B/s |
| TCP | 10 | 90.1% | 112.9 ms | 292.1 ms | 100.1 ms | 10.0/s | 688 B/s |
| TCP | 50 | 89.2% | 79.8 ms | 278.6 ms | 24.4 ms | 48.2/s | 3,180 B/s |
| UDP | 10 | 91.4% | 121.3 ms | 284.5 ms | 109.6 ms | 10.0/s | 687 B/s |
| UDP | 50 | 81.2% | 67.4 ms | 255.1 ms | 27.1 ms | 47.7/s | 2,861 B/s |
| MQTT QoS 0 | 10 | 76.7% | 178.6 ms | 364.8 ms | 90.0 ms | 10.0/s | 688 B/s |
| MQTT QoS 0 | 50 | 85.2% | 83.0 ms | 228.3 ms | 18.8 ms | 46.0/s | 3,103 B/s |
| MQTT QoS 1 | 10 | 75.5% | 181.0 ms | 422.4 ms | 114.4 ms | 10.0/s | 688 B/s |
| MQTT QoS 1 | 50 | 85.4% | 118.9 ms | 303.3 ms | 26.5 ms | 47.9/s | 3,175 B/s |
| Modbus TCP | 10 | 72.6% | 96.9 ms | 256.9 ms | 110.6 ms | 7.7/s | 524 B/s |
| Modbus TCP | 50 | 36.5% | 54.4 ms | 91.7 ms | 35.1 ms | 18.4/s | 1,199 B/s |

RTT covers only requests that were sent and answered. Low RTT at 50 msg/s for USB and Modbus does not mean the protocol kept up: USB left 897 of 4,500 requests unsent and Modbus left 2,850. UDP lost 407 of 4,500 requests at 50 msg/s and TCP lost none. MQTT RTT is measured to the reply from the ESP32 application, not to the broker's PUBACK.

## Inspection link results

Time from the gateway's request to B's verdict, including the inspection time itself. All 24 jobs completed for each protocol.

| Protocol | Mean | P95 | IP traffic per job |
| --- | ---: | ---: | ---: |
| **Custom TCP** | **212 ms** | **308 ms** | **1,977 bytes** |
| MQTT QoS 1 | 248 ms | 361 ms | 6,630 bytes (both broker legs) |
| Modbus TCP | 971 ms | 1,088 ms | 5,495 bytes |

## Recommendations

| Task | Choice | Why | Why not the others |
| --- | --- | --- | --- |
| Commanding an inspection (ESP32 B) | **Custom TCP** | Lowest time to verdict and least traffic, with no broker to depend on. No benchmark records were lost in normal runs. | MQTT QoS 1 works but adds a broker and over three times the traffic. Modbus took over four times as long per job. UDP would need its own retry and ordering rules. |
| Production parts and counts (ESP32 A) | **USB serial** | 100% on time at 10 msg/s with 0.6 ms jitter, and unaffected by Wi-Fi. The station is next to the gateway. | Every wireless option was slower and far more variable. USB should not be chosen for a steady 50 msg/s: it reached only 40. |
| Operator screen and live status | **HTTP for commands, WebSocket for status** | A browser needs no extra software, and one connection carries live updates. | HTTP and WebSocket were not benchmarked. This choice rests on browser support, and both run over TCP. |
| Operator status and commands for other clients | **MQTT**: status at QoS 0, commands at QoS 1 | The broker provides logins and per-topic permissions, and several clients can subscribe. A newer status replaces a lost one, so QoS 0 is enough. | QoS 1 did not lower measured delay, so it is used only where a command must be redelivered. |
| Loss-tolerant high-rate telemetry (not used today) | **UDP** | Lowest median RTT of the wireless profiles that kept close to 50 msg/s (40.7 ms). | It lost 9% of requests at that rate, so it is unsuitable for commands or verdicts. |
| Connecting to existing PLC equipment (not used today) | **Modbus TCP** | Standard registers that industrial devices already understand. | It needs several transactions per message and achieved 18 of 50 msg/s, so it suits slow polling. |

No protocol's own acknowledgement counts as finished work. A TCP ACK, an MQTT PUBACK and a Modbus write response only show delivery. The application reports received, accepted and completed separately, with the verdict in the completed message.

## Limits

These results describe one hotspot, two ESP32 boards and this firmware. Wi-Fi conditions changed between sessions, so small differences between wireless protocols should not be treated as general rankings.
