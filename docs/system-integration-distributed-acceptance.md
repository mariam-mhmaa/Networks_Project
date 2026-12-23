# Batch 5K distributed system acceptance

This report records the Windows Mobile Hotspot session. See [phone-hotspot migration](system-integration-phone-hotspot.md) for the later topology and acceptance evidence.

## Physical setup and evidence

The session started from `d580885c792f6992b230b9520f0e1fccb097ab95` on
`milestone2/system-integration`. Evidence is under `build/batch5k-20261223-093733Z/` on the gateway. The copied, closed Batch 5J ledger preserves production history and durable part allocation.

| Device or service | Verified endpoint |
| --- | --- |
| Gateway laptop and isolated 2.4 GHz `MCT431-LAB` hotspot | `192.168.137.1/24`, `Local Area Connection* 10` |
| Separate controlling operator laptop | `192.168.137.186`, gateway HTTP/WebSocket on port `8080` |
| A | `COM3`, exclusive USB ATR/SLIP in Production. Benchmark DHCP address `192.168.137.118` was discovered by its Wi-Fi MAC. |
| B | `COM5` diagnostics, custom TCP `192.168.137.233:5001`, MAC and application heartbeat verified |
| MQTT | Authenticated production broker `192.168.137.1:1883`. Separate benchmark broker `192.168.137.1:1884`. |

The second laptop verified TCP reachability on 8080 and 1883. Gateway access records confirm that its browser held the controlling lease over WebSocket and submitted HTTP commands. On the second laptop, use these setup commands:

```powershell
Get-NetIPConfiguration | Where-Object IPv4Address | Format-List InterfaceAlias,IPv4Address,IPv4DefaultGateway
Test-NetConnection -ComputerName 192.168.137.1 -Port 8080
Test-NetConnection -ComputerName 192.168.137.1 -Port 1883
Start-Process 'http://192.168.137.1:8080/'
```

The private capture uses the hotspot adapter and Npcap loopback. It includes B TCP, operator HTTP/WS, both brokers, and A's wireless benchmark ports. Original broker authentication frames stay private. The session preserves the gateway access log, A serial trace, B serial log, timing observations, association snapshots, stopped ledger and downloaded batch histories. Test results must identify what actually ran on the separate PC.

## GUI and backend inventory

| Area | Existing or added support | Acceptance boundary |
| --- | --- | --- |
| Modes and readiness | Production and Benchmark controls, station freshness, readiness guards and four production states | Mode changes retain hardware ownership gates. Actual B verdicts and station boot evidence are outside the browser. |
| Production settings and controls | Target, timings, N/K, capacity, block/fault, Start, Pause, Apply settings, Resume, Stop | The gateway validates and applies settings. Previously accepted operations keep frozen settings. |
| Status and recovery | Counts, actual part IDs, B verdicts, waiting inventory, displayed reservations, stale state, Restart/Recover, safe continuation and explicit old-scope closure | Batch history links to per-operation delivery, acceptance and completion. The displayed countdown is an estimate. |
| History | Browser batch list, station-operation detail and report download | The stopped SQLite ledger remains the durable source. |
| Benchmark configuration | Six profiles, payload, rate, message count, Normal and standard Controlled faults | The GUI uses the existing benchmark engine. Custom sequence targets, explicit wire duplication and campaign orchestration are CLI features. |
| Benchmark results | Measured rate, RTT/variability, goodput, delivery, error counts and recovery. Summary/request/event CSV and manifest links. | The browser opens outputs for the most recently observed GUI run. The accepted full campaign is a separate offline archive. |
| Benchmark cancellation | The GUI disables conflicting modes and new runs while one is active. The standalone process can be interrupted through its CLI. | The browser has no mid-run abort action. Use bounded short GUI pilots and wait for terminal status. |
| MQTT | Authenticated MQTT CLI and the existing broker run alongside browser HTTP/WS | Browser and authenticated MQTT share one controlling lease. Browser packets use HTTP/WS. |

The scoped GUI change passed 39 operator tests, 50 benchmark tests and nine browser checks. The focused preset test verifies all four actual standard fault events in the software fixture. It also verifies the normal default for earlier command envelopes.

## Remote production and operator LAN interruption

The first two remote six-part batches, 16 and 17, produced and inspected all six parts and returned four PASS and two FAIL each. Their recorded capacity was five, so they supply valid verdict and timing evidence without covering the requested capacity-one setting. Batch 18 used capacity one with the Fault policy. It stopped at the capacity fault, then the remote Stop closed the batch incomplete with one produced, zero inspected and seven unstarted.

Batch 20 retained the default 2000/3000 ms timings and capacity five. Batch 21 changed the capacity to one and retained the default timings. Both attempts are preserved separately from the timing-pair check. The dashboard takes seconds. Enter `0.100` and `0.250` in the first run, then `0.250` and `0.100` in the second. Enter the desired settings anew after a full page reload.

In Batch 19, the operator laptop disconnected during accepted part 61. The hotspot association log independently recorded only the operator laptop's disappearance while B remained associated. The gateway paused at `09:51:08.050 UTC`, about 5.227 s after the last captured remote WebSocket text frame 81469. The hotspot first listed the operator absent at `09:51:08.296 UTC` and associated again at `09:51:16.965 UTC`. The association sampler's status can lag the wire observations. Both physical station links remained fresh during the interval. The gateway retained accepted work, issued no new production after the pause and accepted renewed browser liveness without automatically resuming. The remote GUI applied new settings and explicitly resumed after reconnecting.

Batch 19 completed eight inspections, five PASS and three FAIL. Production changed from 1500 to 750 ms. Inspection changed from 45000 to 3500 ms, with N=3 K=-1 changing to N=4 K=-2. The ledger preserves the settings that belonged to each accepted job. The independent gateway-side request to enter Benchmark during active production returned HTTP 409, `Finish or close production work before changing mode`. That request was a backend test separate from the browser interactions.

The bounded queue and LAN results live in `distributed-batches/`, `01-preflight/lan-loss-proof.json` and `01-preflight/lan-loss-packet-correlation.json`. Use `frame.number in {81469 84098} && tcp.port == 8080` to annotate the last remote WebSocket text frame before pause and the first observed remote text frame afterward. The second trace comes from the renewed connection. Verify the pause and explicit Resume in the application timeline and gateway access log.

The existing Batch 5J J10 result remains blocked. Windows Mobile Hotspot allows observing station associations and does not provide a verified control to disconnect B alone while A and the remote operator remain connected. Batch 5K's remote operator outage covers the operator loss case only. The baseline evidence archives were checked against their recorded SHA-256 values. The results are in `01-preflight/prior-evidence-integrity.json`.

Use `ip.addr == 192.168.137.186 && tcp.port == 8080` for the remote GUI, `ip.addr == 192.168.137.233 && tcp.port == 5001` for the physical inspection station, and `ip.addr == 192.168.137.186 && tcp.port == 1883 && (mqtt.msgtype == 3 || mqtt.msgtype == 4)` for remote MQTT command and acknowledgement traffic. Keep the original capture in the restricted evidence directory. Review screenshots for secrets before sharing any packet or broker extract.

## Examiner demonstration checklist

1. Confirm separate-PC association, HTTP and WebSocket, both live stations, the browser's controlling lease, Production and closed Idle.
2. Run the two six-part workloads at 100/250 ms and 250/100 ms, N=3, K=-1, capacity one, Wait for space. Verify the actual capacity in the batch reports.
3. Select Raise Fault at capacity one and a slow inspection duration. Observe Fault, explicitly Stop, then verify the truthful incomplete report.
4. Use the examiner's runtime settings. Pause, wait for Apply settings, acknowledge the new settings and explicitly Resume. Verify old and new per-part settings in Batch history and download the report.
5. While a physical job is accepted, remove only the operator laptop from Wi-Fi. Check the stale browser, safety pause and reconnection without automatic Resume.
6. While production is active confirm the mode button is disabled. Independently confirm the server refuses the active request. Once Idle, enter Benchmark from the browser and run USB serial, TCP, UDP, MQTT QoS 0, MQTT QoS 1 and Modbus TCP short pilots, plus the standard controlled-fault preset.
7. Return to Production from the browser, confirm fresh A readiness and closed scopes, and finish a new batch while preserving earlier history. Ordinary mode transitions use no gateway restart.
8. Use the separate laptop's portable MQTT client to confirm the browser lease, release it, and exercise authenticated commands and the authorized rejection cases. Match broker denial and gateway admission records.

The [traceability matrix](milestone2-traceability.md) maps the assignment requirements to their implementation, evidence and remaining checks.
