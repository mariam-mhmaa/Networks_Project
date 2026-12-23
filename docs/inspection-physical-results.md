# ESP32 B inspection carrier comparison: physical results

Status: **standalone physical comparison complete; complete production integration pending**.
Measured on 22 December 2026 on one ESP32 B (COM3) and the gateway PC joined to
the same iPhone hotspot. B was `172.20.10.3`; the gateway and MQTT broker were
`172.20.10.11`. The production gateway was stopped while the standalone
evaluator controlled B. ESP-IDF 6.1 was used to build and flash a distinct B
image for each carrier. The Wi-Fi and broker passwords remain in ignored local
configuration, never in this report.

## Workload and counting rules

Each carrier used three normal and three controlled-fault repetitions, with
eight jobs per repetition, inspection duration 100 ms, rule `N=3, K=-1`, and
the same controller retry/deadline policy recorded in each `inspection.json`.
Fault runs used a duplicate of part 2 and a logical connection close/reopen
at part 5. The reconnect paused 50 ms after B acceptance; it did **not** turn
off B's Wi-Fi or reboot B. A separate two-job pilot and ten configuration
checks preceded the timed runs on each carrier. The checks covered valid and
invalid settings, command ID replay/conflict, and runtime duration/N/K changes.
All three carriers passed all ten checks and both associated jobs.

Latency is gateway request to B application outcome, including the configured
inspection duration. MQTT PUBACK and Modbus write success were not counted as
completion. P95 uses inclusive linear interpolation and SD is sample standard
deviation. Normal and fault observations are separate. The selected fault
repetitions are TCP 01, 02, 04; MQTT 01–03; Modbus 01–03.

| Carrier | Condition | Completed/requested | Mean ms | Median ms | P95 ms | SD ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Custom TCP | Normal | 24/24 | 212.4 | 207.3 | 307.9 | 44.6 |
| MQTT QoS 1 | Normal | 24/24 | 247.7 | 242.3 | 361.1 | 84.8 |
| Modbus TCP | Normal | 24/24 | 970.8 | 922.0 | 1088.0 | 229.2 |
| Custom TCP | Fault | 24/24 | 466.2 | 202.1 | 2344.1 | 736.6 |
| MQTT QoS 1 | Fault | 24/24 | 502.1 | 248.7 | 2340.4 | 704.0 |
| Modbus TCP | Fault | 24/24 | 1211.3 | 926.7 | 3504.1 | 898.4 |

The normal sample count is 24 per carrier; the fault sample count is also 24
per carrier. No selected run had an unsuccessful, unresolved or unattempted job.
All 144 selected job results matched the original part/job/run identity and
the B rule. Each selected fault run verified duplicate suppression and one
recovered original job. Across three recoveries, mean time was 2270.5 ms
(TCP), 2206.3 ms (MQTT) and 2780.0 ms (Modbus). Recovery has only three
samples per carrier, so its P95 and SD are descriptive rather than stable
estimates.

**Preserved unsuccessful fault attempt:** `tcp-fault-03` completed all eight
jobs with correct verdicts and duplicate suppression, but the target job
finished before the planned reconnect. It therefore had no recovery sample
and failed the fault verification criterion. It remains in the all-attempts
comparison CSV and capture directory, and appears with a red X on the
all-attempts completion plot. `tcp-fault-04` repeated the experiment and passed.
Including the extra attempt gives 152 completed jobs across 19 timed runs;
that count must not be confused with the 144 jobs in the matched comparison.

## Captured overhead

Original PCAPNG files were captured for every timed run. The capture summary
counts actual `ip.len` bytes for IPv4/TCP packets on the carrier port, including
IP and TCP headers, connection setup, ACKs, retransmissions, heartbeats,
Modbus polling and idle traffic within the fixed window (15 s normal, 22 s
fault). It excludes Wi-Fi link-layer headers and other ports. The evaluator's
JSON send/receive counters are separate application-layer quantities. Normal
traffic totals below span three runs and 24 jobs.

| Carrier | Gateway/PC to B or broker IP bytes | B to gateway/broker IP bytes | Broker local leg IP bytes | Total IP bytes | Total per completed job |
| --- | ---: | ---: | ---: | ---: | ---: |
| Custom TCP | 10,294 | 37,152 | — | 47,446 | 1,977 |
| MQTT QoS 1 | 16,110 broker→B | 73,079 B→broker | 69,928 gateway↔broker | 159,117 | 6,630 |
| Modbus TCP | 45,859 | 86,009 | — | 131,868 | 5,495 |

For MQTT the Wi-Fi leg totals 89,189 IP bytes and the gateway/broker loopback
leg totals 69,928. Both were captured; summing them represents traffic at both
broker hops, not a single radio hop. The MQTT packet capture is plaintext and
may contain authentication material, so it stays in ignored local evidence.
Four MQTT captures reported one Wi-Fi packet `flushed` each at capture stop;
the byte totals are therefore observed lower bounds for those runs. TCP and
Modbus captures reported no drops in their matched runs. See
`inspection-output/analysis-physical-selected-02/overhead.csv` for each direction,
interface, packet count, frame bytes, IP bytes, TCP payload bytes, TCP
retransmissions and SYN count. This is capture-window traffic, not pure
per-message protocol overhead.

## Runtime resources and firmware

The minimum values observed in B serial resource lines over the six selected
timed runs per carrier were:

| Carrier | Image bytes | Minimum free heap | Minimum heap watermark | Minimum largest block | Minimum inspection task stack free |
| --- | ---: | ---: | ---: | ---: | ---: |
| Custom TCP | 805,536 | 105,388 | 100,236 | 102,400 | 4,884 |
| MQTT QoS 1 | 806,816 | 101,488 | 96,384 | 98,304 | 2,548 |
| Modbus TCP | 806,240 | 95,572 | 92,444 | 90,112 | 4,528 |

These are runtime measurements under this workload. They do not replace a
stress test or the linked DRAM figure. The firmware SHA-256 values are:

| Carrier | Flashed image SHA-256 |
| --- | --- |
| Custom TCP | `4a51c580077b3a424165769fa146cebcd014f38bb1ff4b4bf623776b1f8adfea` |
| MQTT QoS 1 | `f8e6b8abaf273535440aacec07bd6aca7d1b90d9bfff4692e98849c6fc0421fe` |
| Modbus TCP | `b4c9b0b526965c97792d711d5e034a17c45fc327da25aa947a37d7dc29bb550c` |

The source baseline for each run was commit
`48a100464248a06ed475f6c53f418c98cade1b4c`. The evaluator marked the
worktree dirty because `.vscode/settings.json` contained an unrelated local
change; the inspection source used by the runs was that commit. The capture
analysis helper was added after physical acquisition and does not change B
firmware or evaluator timing.

## Software verification in this session

From the project virtual environment, the gateway inspection suite passed
11 tests and the station inspection suite passed 54 tests, with no skips.
The Windows native application, TCP transport and mailbox fixtures therefore
ran successfully with the available MSVC setup; the earlier toolchain block
did not recur. The previously intermittent repeated-progress timing test
passed three additional isolated executions. Those executions support this
run's stability but do not prove that a scheduling-sensitive test cannot
fluctuate on other hosts. The physical Modbus experiment exercised normal
polling and logical reconnect, but did not inject a B event-loop stall longer
than the three-second idle limit. The source ticks the station protocol before
checking that limit; the delayed timer/reconnect behavior still needs a
dedicated physical or native fault fixture.

## Packet and serial annotations

- TCP: `tcp-normal-01/capture.pcapng`, frame 23 is the gateway's length-prefixed
  JSON `INSPECT` for part 4. Frames 24 and 26 are B's separate `RECEIVED` and
  `ACCEPTED`; frame 28 carries `COMPLETED` with `FAIL`. The job ID ends `000004`
  in all four application messages. Display filter: `tcp.port == 5001`.
- MQTT: `mqtt-normal-01/capture.pcapng`, frames 29 and 38 show the same request
  topic on the local gateway→broker and Wi-Fi broker→B legs. Frame 43 shows
  B→broker acknowledgement/result topic traffic; multiple MQTT messages may
  share one TCP segment. Filter: `tcp.port == 1883 && mqtt`. Redact CONNECT
  credentials before sharing any screenshot or capture.
- Modbus: `modbus-normal-01/capture.pcapng`, frames 10 and 11 are a matched
  function 16 write transaction with transaction ID 4. Use Decode As
  Modbus/TCP on port 5502; inspect the later reads for application completion.
  A successful write alone is not a verdict.
- The `b-serial.log` in each run records Wi-Fi/broker/service readiness and
  repeated heap/stack resource lines. `inspection.json`, `jobs.csv`,
  `events.csv` and `capture.log` in the same directory tie packet evidence to
  the evaluator's run and image ID.

## Recommendation and limits

**Select custom TCP for the next complete-system integration test.** It had
the lowest observed normal latency and variability, the least captured IP
traffic in this setup, no broker dependency, and successful duplicate and
logical-recovery checks. MQTT also completed every selected job and provides
decoupled pub/sub and broker access control, but the broker and its two traffic
legs added operational setup and measured bytes. Modbus TCP offers a familiar
industrial register interface, but this implementation's polling produced
substantially higher observed latency and traffic. These are conclusions from
this hotspot and workload, not general protocol performance guarantees.

The custom framing and state machine require project-specific maintenance;
MQTT requires a broker; Modbus requires careful register/sequence management.
None of these isolated hotspot measurements establishes suitability for an
untrusted industrial network. The tests used a logical carrier reconnect,
not B Wi-Fi loss, broker outage or B power loss. The Modbus service's behavior
during an event-loop stall beyond its idle timeout remains unverified.
The physical campaign does not test the A USB link, production queue, operator
lease or complete-system recovery. Those must pass with the chosen TCP image
before the inspection task is complete.

## Next complete-system run when A is available

B is currently flashed with the custom TCP image listed above. The local
production broker is listening on the gateway hotspot address and now has
separate `station_b`, `gateway_inspection`, `gateway_operator` and `operator`
roles. An authenticated operator→gateway command and gateway→operator result
exchange passed as a broker preflight. A is with the teammate for benchmark
work, so no A or complete-system result is claimed here.

When A is available, identify its **new** COM port, verify the current PC and
B IPs, and ensure A is running the integrated image in Production mode. From
the repository root, with B still powered and the production broker running:

```powershell
$creds = Get-Content "$env:USERPROFILE\MCT431-local-broker\credentials.json" -Raw | ConvertFrom-Json
$env:MCT431_OPERATOR_GATEWAY_USERNAME = 'gateway_operator'
$env:MCT431_OPERATOR_GATEWAY_PASSWORD = $creds.gateway_operator
New-Item -ItemType Directory -Force inspection-output/integration | Out-Null
.\.venv\Scripts\python.exe -B -m gateway.operator COMx 172.20.10.3 --inspection-protocol tcp --host 172.20.10.11 --operator-mqtt-host 172.20.10.11 --state-file inspection-output/integration/production.sqlite3 --serial-trace inspection-output/integration/a-serial.jsonl
```

Replace `COMx` with A's port and replace both IPs if the hotspot assigned new
ones. Do not use B's COM3 for A. Open `http://172.20.10.11:8080` on the
operator PC connected to the same hotspot. Run a six-part batch with production
100 ms, inspection 250 ms, `N=3, K=-1`, queue capacity 1, full policy `block`;
then a second six-part batch with production 250 ms and inspection 100 ms.
Check queue behavior, B's four PASS/two FAIL verdicts, the original IDs and
separate receipt/acceptance/completion events, closure and A/B readiness.
Record operator screenshots, gateway log, A serial trace, B serial log and
SQLite history in a new local evidence directory. Test safe recovery with the
teammate using an agreed physical fault that does not remove the operator PC's
hotspot connection. The production broker credentials for the operator PC need
secure transfer outside Git and this report.

## Reproduction and submission evidence

Run the two inspection suites and follow
[the physical runbook](inspection-experiment.md). The matched raw directories
are `inspection-output/{tcp,mqtt,modbus}-{normal,fault}-0N` with the TCP fault
exception documented above. Selected-run aggregates and plots are in
`inspection-output/analysis-physical-selected-02/{comparison.csv,overhead.csv,latency.png,completion.png,aggregate.json}`.
The separate `inspection-output/analysis-physical-all-02` comparison and
completion plot retain the extra TCP fault attempt visibly.
Preserve these local, ignored directories and the original PCAPNGs in a secure
backup; do not commit plaintext MQTT captures or local credentials. A final
submission still needs redacted, annotated Wireshark screenshots, complete
production logs, architecture/state diagrams and a contribution table.

Member 2's specific inspection work evidenced here: configured and flashed
B's three carriers; checked physical configuration, verdict and duplicate
behavior; performed the matched hotspot experiments; retained B serial and
packet evidence; measured runtime resource margins; and analyzed carrier
latency, recovery and traffic. The project brief states no AI-use disclosure
rule. Confirm any current course or instructor disclosure policy before
submission.
