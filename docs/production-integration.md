# Milestone 2 integrated production verification

## System and ownership

Use ESP32 A, ESP32 B, two USB data cables, a gateway PC and an operator PC on the same isolated WPA2 hotspot. The A cable stays on the gateway and carries UART0 at 115200 8N1. B's USB is for power and flashing. The gateway normally talks to B over Wi-Fi. Find IP addresses from the hotspot leases. Use the actual addresses in place of A at 192.168.4.2, B at 192.168.4.3 and the gateway/broker at 192.168.4.1 below.

The Python inspection controller and B's shared firmware own all inspection lifecycle decisions. The operator HTTP, WebSocket and MQTT interfaces share one service, command ID registry and controlling-operator lease. A owns production and benchmark mode admission independently. A mode change uses a nonce-correlated serial request, a persistent NVS selection, a software restart and a fresh mode probe. A refuses to leave production until its run scope is closed. The gateway admits a switch only while idle, releases its serial reader before mode control, and requires a fresh idle A heartbeat before restoring production. A failed switch leaves production fenced until **Production** succeeds. A gateway restart while A is in Benchmark mode can recover through **Production** when A is disconnected in the dashboard. Wi-Fi responder tasks only start in Benchmark mode. Production station state is allocated only in Production mode.

```mermaid
stateDiagram-v2
    [*] --> Production
    Production --> Transition: Idle and both scopes closed
    Transition --> Benchmark: A confirms benchmark boot
    Benchmark --> Benchmark: Run and save benchmark
    Benchmark --> Transition: No benchmark active
    Transition --> Production: A confirms production and fresh closed heartbeat
    Transition --> Fault: Timeout or failed confirmation
    Fault --> Transition: Explicit Production recovery
```

## Broker and local settings

Use the existing Python environment with the repository requirements. Use ESP-IDF 6.1 and an installed Mosquitto. Copy the [production broker configuration](examples/mosquitto-production.conf) and [ACL](examples/mosquitto-production.acl) outside Git, set the listener to the gateway's hotspot address and use absolute local paths. Configure separate passwords interactively in that directory:

```powershell
mosquitto_passwd -c production.passwd operator
mosquitto_passwd production.passwd gateway_operator
mosquitto_passwd production.passwd gateway_inspection
mosquitto_passwd production.passwd station_b
mosquitto -c mosquitto-production.conf -v
```

Set paired environment variables with suffixes `_USERNAME` and `_PASSWORD`. Use prefixes `MCT431_OPERATOR_GATEWAY` for the gateway operator bridge, `MCT431_INSPECTION_MQTT` for the gateway inspection client, `MCT431_OPERATOR` for the CLI operator and `MCT431_STATION_B` for the ACL check. Configure station_b in B's local menuconfig. Keep these values and password files outside Git. The configured listener denies anonymous access and disables retained publications. Plain MQTT authenticates via the broker and authorizes topics via ACLs. It sends credentials and messages without transport encryption. Optional Python `--operator-mqtt-ca`, `--inspection-ca` and client `--ca` use a certificate-verified TLS listener. The brief does not require TLS. B's firmware MQTT is plaintext and intended for the isolated lab listener. [Mosquitto configuration reference](https://mosquitto.org/man/mosquitto-conf-5.html).

Under `mct431/operator/v1/`, the operator writes `alive` and `command/<action>` at QoS 1. The gateway publishes periodic `status` at QoS 0, and correlated `receipt`, `ack` and terminal `result` at QoS 1. The receipt carries the original registration time, the ACK carries admission, and the result carries the completed or unresolved action. Clean sessions and the current gateway boot ID fence stale commands. The broker rejects unauthorized publishers before the gateway sees them, so broker-level denial evidence belongs in the broker log.

Use a separate benchmark broker instance with [benchmark configuration](examples/mosquitto-benchmark.conf) on port 1884 on the gateway hotspot interface. Set this port in A's benchmark MQTT menu and in any CLI or campaign MQTT profile. The production ACL and topics are independent of benchmark topics.

## Flash A and B

Close gateway/monitors and verify each COM number in Device Manager. From the repository root:

```powershell
Set-Location stations/benchmark/firmware
idf.py set-target esp32
idf.py menuconfig
idf.py build
idf.py -p COM5 flash
Set-Location ../../..
Set-Location stations/inspection
idf.py set-target esp32
idf.py menuconfig
idf.py build
idf.py -p COM6 flash
Set-Location ../..
```

On A select **Integrated production and benchmark image**, enable Wi-Fi and all needed benchmark responders, and set the benchmark broker endpoint. A's shared UART is fixed at 115200 in the integrated image. No reflash is needed for mode changes. On B supply Wi-Fi settings and select the matching inspection carrier. Start with custom TCP. Rebuild and flash B when evaluating the other B carriers. Menuconfig stores credentials in ignored local files.

## Production, operator and mode checks

From the repository root, replace the endpoints and run:

```powershell
python -B -m gateway.operator COM5 192.168.4.3 --inspection-protocol tcp --host 192.168.4.1 --state-file local-production.sqlite3 --operator-mqtt-host 192.168.4.1 --benchmark-output benchmark-output/ui --benchmark-station-host 192.168.4.2 --benchmark-broker-host 192.168.4.1 --benchmark-broker-port 1884
```

Open the gateway's HTTP UI on port 8080. Wait for both stations and the operator lease. Run six parts with production faster than inspection, queue capacity one and the block policy. Verify unique part and job IDs, receipt, acceptance and completion, no more than one waiting part, and verdicts from B. Reverse the timing to verify the nearly empty queue. During a batch request Benchmark mode. Admission must refuse it. End or finish the batch and wait for both close results. Enter Benchmark, choose a profile and start an eight-request pilot. Production start must be refused during the experiment. Download the summary and retain raw evidence from its run directory. Return to Production, verify a fresh A boot and both stations ready, then start another batch. The UI displays B's selected carrier and gateway operator MQTT connectivity.

To give the MQTT CLI the shared lease, close the browser tab and allow its lease to expire. Then run:

```powershell
python -B -m gateway.operator.mqtt_client --host 192.168.4.1 status
$fields = Join-Path $env:TEMP 'mct431-start.json'
'{"batch_size":6,"production_time_ms":100,"inspection_time_ms":250,"N":3,"K":0,"queue_capacity":1,"full_policy":"block"}' | Set-Content -LiteralPath $fields -Encoding ascii
python -B -m gateway.operator.mqtt_client --host 192.168.4.1 --command-id DEMO-MQTT-1 start --fields-file $fields
python -B -m gateway.operator.mqtt_client --host 192.168.4.1 --command-id DEMO-MQTT-1 start --fields-file $fields
'{"batch_size":0}' | Set-Content -LiteralPath $fields -Encoding ascii
python -B -m gateway.operator.mqtt_client --host 192.168.4.1 start --fields-file $fields
python -B -m gateway.operator.check_acl --host 192.168.4.1
```

The CLI renews the lease during its active command. If the resulting batch outlasts client liveness, expect the existing safe pause until the operator returns and explicitly resumes. For this smoke test keep serving liveness through the browser after the MQTT lease expires, or make the batch short enough to finish first. The duplicate command must refer to the original batch and never start another. Invalid input must be rejected, and a station-role publication must be denied in the broker log and absent from the operator command subscription. Repeat with missing/wrong operator credentials and expect CONNECT refusal. Use test credentials and redact or protect plaintext MQTT captures.

## Benchmark and inspection experiments

For CLI benchmark pilots or the full campaign, select Benchmark in the UI and stop the gateway while no benchmark is active. A retains the chosen mode across port reopen. Run [all six protocol pilots and the campaign](benchmark-workflow.md) with A's IP, the real COM and MQTT port 1884. For the explicit wire duplicate pilot write a local JSON plan containing `{"name":"wire-demo","wire_duplicate":[1]}` and pass `--condition controlled-fault --fault-file <path>` to the benchmark CLI. Verify two transmissions with the same ATR and a separate fault event. For the standard plan verify omitted, corrupt-after-CRC, tracker duplicate and reconnect evidence. Restore production with the dashboard after restarting the gateway. The dashboard and standalone CLI must have exclusive access during their respective experiments.

To compare actual inspection, close any B run and stop the production gateway so the comparison tool owns B. Use a distinct output directory each time and reconfigure B for the named carrier. Repeat equivalent settings and fault targets for each profile:

The detailed pilot, capture, runtime resource and statistical procedure is in
[inspection-experiment.md](inspection-experiment.md). Its two-job pilots precede
the eight-job examples below; save separate normal and fault repetitions.

```powershell
python -B -m gateway.inspection.evaluate --physical --profile tcp --host 192.168.4.3 --jobs 8 --inspection-ms 100 --n 3 --k 0 --duplicate-part 2 --reconnect-part 5 --output inspection-output/tcp-1
python -B -m gateway.inspection.evaluate --physical --profile mqtt --host 192.168.4.1 --jobs 8 --inspection-ms 100 --n 3 --k 0 --duplicate-part 2 --reconnect-part 5 --output inspection-output/mqtt-1
python -B -m gateway.inspection.evaluate --physical --profile modbus --host 192.168.4.3 --jobs 8 --inspection-ms 100 --n 3 --k 0 --duplicate-part 2 --reconnect-part 5 --output inspection-output/modbus-1
python -B -m gateway.inspection.evaluate --analyze inspection-output/tcp-1 inspection-output/mqtt-1 inspection-output/modbus-1
```

Compare completed inspection counts, request-to-result latency and stage evidence, confirmed execution counters, logical recovery and application bytes. Use capture byte totals for actual carrier and network overhead. Retain unresolved outcomes and explicit scope closure. The duplicate test resubmits a completed job ID and verifies the same verdict without adding an execution. The reconnect test closes the gateway link after the selected job's acceptance, waits 50 ms and attempts reconnect. Recovery time requires matching completion after reconnection. If completion wins the race before the disconnect, that attempt has no recovery sample. Choose a final protocol only after physical measurements and the final demonstration.

## Requirement-to-evidence checklist

| Brief reference | Pass criteria | Keep |
| --- | --- | --- |
| I, II–VI, XI | Both modes selectable without reflashing A. Production closes cleanly and resumes with fresh readiness. Queue behavior and B rule respond to runtime settings. | Mode screens, before/after batch reports, A serial trace, production SQLite. |
| VII–IX, Milestone 2.1 | Each carrier preserves job IDs, stages and verdict. Replayed jobs preserve verdict and count. Closed scopes and stale boot evidence cannot restart work. | Inspection raw jobs/events CSV, JSON, boot/status evidence, original capture. |
| X, Milestone 2.2 | Authorized commands receive separate acceptance and completion. Invalid commands and unauthorized station publications leave production unchanged. | Gateway rejection log, broker denial log, correlated MQTT acknowledgement/result, batch history. |
| Milestone 2.3–4 | Six profiles complete scheduled runs. Deliberate omissions, duplicates, corruption and reconnects have corresponding events and honest missing/late counts. | Per-run manifests and CSV, captures, counters, benchmark raw analysis figures. |
| Milestone 2.5 | Compare the same workloads and document trade-offs with actual units. | Inspection comparison, campaign repetitions, decision from measured results. |

Use Wireshark display filters `tcp.port == 5001` for custom inspection, `tcp.port == 5502` for Modbus inspection, and `tcp.port == 1883 && mqtt` for authenticated inspection and operator MQTT. Use Decode As Modbus/TCP on 5502. Use `tcp.port == 5101`, `udp.port == 5102`, `tcp.port == 1884`, `tcp.port == 1502`, and `udp.port == 5103` for benchmarks. Keep the original captures and a short annotated extract. Record firmware IDs, carrier selection, gateway logs and evidence paths. Device resets, physical link interruption and logical close/reconnect are separate observations.

## Software verification boundary

ESP-IDF 6.1 linked integrated A and both alternative B images. The 1 MiB application slot had 24% free on A and 23% on both B variants. A uses 37,203 bytes of linked DRAM before allocating production history or starting Wi-Fi. B uses 157,967 bytes for Modbus and 154,359 for MQTT. During the physical pilots, confirm runtime heap and task stacks under the selected workload. Host fixtures cover the gateway lifecycle across all three carrier choices but do not run over ESP32 radio links. The real broker authorization check, both boards' runtime behavior and the physical campaign need lab verification. Missing MSVC, FastAPI, httpx and aiohttp still block legacy native and HTTP integration suites in the available Python environments. The existing browser protocol suite ran through bundled Node.
