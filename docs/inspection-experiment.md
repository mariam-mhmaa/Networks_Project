# Inspection carrier comparison: physical runbook

This runbook concerns **actual inspection jobs** on ESP32 B, not the six-profile
ATR campaign on ESP32 A. Software fixtures and firmware builds are preparation;
only on-wire runs with B support a carrier recommendation. Keep custom TCP,
MQTT QoS 1 and Modbus TCP implementations in the repository as baselines.
The December 2026 physical comparison and its remaining integration boundary
are recorded in [the inspection results](inspection-physical-results.md).

## What is being compared

```mermaid
flowchart LR
    E[Gateway inspection evaluator] -->|CONFIGURE, INSPECT, QUERY, CLOSE| C[Selected carrier]
    C --> B[ESP32 B station protocol]
    B -->|RECEIVED, ACCEPTED, COMPLETED or REJECTED| C
    C --> E
    B -->|runtime heap and task stack log| S[B serial capture]
```

B alone computes FAIL when `(int64(part_id) + K) % N == 0`. A CONFIGURE
command applies inspection duration and rule parameters at runtime; each
accepted job freezes those settings. The evaluator records request-to-outcome
on its own monotonic clock, including B's configured inspection time. It is
**not** the ATR round-trip-time metric. TCP ACK, MQTT PUBACK and Modbus FC16
success are delivery evidence, not B application completion.

The gateway controller uses at most two retransmissions of the immutable
request, two QUERY attempts, one-second receipt/acceptance/query windows,
configured duration plus two seconds for completion, and an absolute limit of
configured duration plus ten seconds. Record any policy change in the run
metadata. The evaluator requires 1–64 jobs per B run; a fresh firmware boot
changes B's boot ID and loses its RAM duplicate history. Duplicate suppression
is boot/run scoped, not durable across power loss.

## Software verification boundary

Run `python -B -m unittest discover -s gateway/inspection/tests -p "test_*.py"`
and `python -B -m unittest discover -s stations/inspection/tests -p
"test_*.py"` from the repository root. The carrier fixtures are mocked or
localhost checks. The native B application/TCP/mailbox fixtures use Visual
Studio 2022 Build Tools on Windows. Set `B_VCVARS64` if `vcvars64.bat` is
installed at a nonstandard path; alternatively set `CC` for the mailbox
fixture. Successful localhost execution does not establish ESP32 radio behavior.
The Modbus service ticks accepted work before socket processing and drops an
idle connection after three seconds; an event-loop stall past that limit
should preserve B's cached application result for QUERY on reconnect. This
specific stall/recovery path remains unverified by native and physical tests.
If a stall makes B report an elapsed duration beyond the controller's allowed
margin, the controller must leave the job unresolved rather than count its
verdict; retain that attempt as a fault result.

## Exclusive setup and pilots

1. Stop the production gateway and other evaluators before controlling B. Its
   current application must be idle with no open run. Keep its USB cable for
   power and serial evidence; COM may change when another board is connected.
2. Put gateway PC and B on the same isolated 2.4 GHz WPA2 network. Note the
   current B and gateway/broker IPv4 addresses. Close B's serial monitor before
   flashing. Do not put hotspot or broker passwords in version control.
3. In `stations/inspection`, use ESP-IDF 6.1 `idf.py menuconfig`. Set the Wi-Fi
   SSID/password, select **one** inspection carrier, and enable
   `INSPECTION_RESOURCE_LOG` for all three measured builds. Keep the TCP
   diagnostic echo **off**. For MQTT set broker IPv4, port 1883 and the
   `station_b` credentials. Build, flash B's actual COM port and save the
   firmware SHA, Git commit, non-secret configuration and startup serial log.
   Rebuild and reflash B for every carrier change. The running gateway carrier
   must match B's flashed image.
   From the repository root, obtain the image identifier with
   `(Get-FileHash stations/inspection/build/esp32_b_inspection.bin -Algorithm SHA256).Hash`.
   Supply that 64-character value to each evaluator call with
   `--firmware-sha256 <HASH>` after confirming it is the image just flashed.

   On the current Windows workstation, a normal PowerShell terminal from the
   repository root can load ESP-IDF and run the actual steps:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned -Force
   $env:IDF_TOOLS_PATH = 'D:\Espressif'
   $env:IDF_PYTHON_ENV_PATH = 'D:\Espressif\tools\python\v6.1\venv'
   . 'D:\esp\v6.1\esp-idf\export.ps1'
   idf.py -C stations/inspection menuconfig
   idf.py -C stations/inspection build
   idf.py -C stations/inspection -p COMx flash
   idf.py -C stations/inspection -p COMx monitor
   ```

   Replace `COMx` with B's **current** port. Close the monitor with `Ctrl+]`
   before the next flash. Do not flash A's port. The local `sdkconfig` containing
   network credentials is ignored by Git.
4. For MQTT, run the documented [production Mosquitto configuration and ACL](production-integration.md#broker-and-local-settings)
   on the gateway hotspot interface. Keep separate `station_b` and
   `gateway_inspection` roles. Set the existing
   `MCT431_INSPECTION_MQTT_USERNAME` and `_PASSWORD` environment variables
   locally for the evaluator. Test real broker authentication and topic ACLs;
   a mocked broker fixture is not interoperability evidence.
5. Run a **two-job pilot** on each carrier. Check setup completion, two matching
   B verdicts, closure, heartbeat, B serial resource lines and captured packets.
   Fix pilot failures before the full experiment. Use a unique output directory
   for every attempt, including failed runs.

From the repository root in a Python environment with project requirements:

```powershell
python -B -m gateway.inspection.evaluate --physical --profile tcp --host <B_IP> --jobs 2 --inspection-ms 100 --n 3 --k -1 --output inspection-output/tcp-pilot-01
python -B -m gateway.inspection.evaluate --physical --profile mqtt --host <BROKER_IP> --jobs 2 --inspection-ms 100 --n 3 --k -1 --output inspection-output/mqtt-pilot-01
python -B -m gateway.inspection.evaluate --physical --profile modbus --host <B_IP> --jobs 2 --inspection-ms 100 --n 3 --k -1 --output inspection-output/modbus-pilot-01
```

Flash the matching B image **before** each line. If a pilot leaves an open or
uncertain run, preserve the output and serial log; reconcile/close it before
starting another. Do not erase evidence to make a later attempt appear clean.

## Measured runs

Use the same network, PC, B board, rule, inspection duration and controller
policy for each carrier. With the production gateway stopped, run three normal
repetitions of 8 jobs per carrier, then three separate controlled-fault
repetitions per carrier. Use `--jobs 8 --inspection-ms 100 --n 3 --k -1`.
For faults add `--duplicate-part 2 --reconnect-part 5`. Use a new output
directory per repetition. The logical reconnect closes and reopens the
gateway's carrier connection after B acceptance, with a 50 ms pause; it is
neither Wi-Fi loss nor B reboot. If completion precedes the interruption,
record no recovery sample and repeat the attempt in a new directory.

Run the evaluator's **separate command-check mode** once for each flashed
carrier before its timed runs. Use a new output directory; it writes
`inspection.json`, `checks.csv`, `jobs.csv`, and `events.csv` and returns a
failure status if any check fails:

```powershell
python -B -m gateway.inspection.evaluate --physical --profile tcp --host <B_IP> --command-checks --inspection-ms 100 --n 3 --k -1 --output inspection-output/tcp-commands-01
python -B -m gateway.inspection.evaluate --physical --profile mqtt --host <BROKER_IP> --command-checks --inspection-ms 100 --n 3 --k -1 --output inspection-output/mqtt-commands-01
python -B -m gateway.inspection.evaluate --physical --profile modbus --host <B_IP> --command-checks --inspection-ms 100 --n 3 --k -1 --output inspection-output/modbus-commands-01
```

The mode checks separate receipt, acceptance and completion of CONFIGURE,
replay of a valid CONFIGURE ID, rejection of N=0 and both
out-of-range durations, replay of a rejected ID, conflict for changed content
under a used ID, and a fresh runtime N/K/duration configuration. It runs one
job under each valid configuration and checks B's version, applied settings,
and verdict. The second duration is 200 ms (or 100 ms when the first is
already 200 ms); N changes to 2 (or 3 when it was already 2), and K changes
to -1 (or 1 when it was already -1). Inspect
`checks.csv` for all ten `passed=True` rows and the two completed jobs before
claiming success. These runs are classified as `command_checks` in analysis
and excluded from normal/fault latency plots because their durations differ.
The native application fixture exercises these cases in software; only the
physical run establishes equivalence on the actual carrier. A configuration
change while a job is still accepted is covered by native application tests;
this mode changes settings while B is idle.

After each run, verify every completed result carries the original job ID,
part ID, batch/run/boot scope, applied settings and B verdict. A duplicate
completed job must replay the same result without incrementing B's execution
counter. After reconnect, QUERY must recover the original accepted job without
another execution. Record unsuccessful, unresolved and unattempted jobs. A
failure remains a failure even if a later repetition succeeds.

## Capture and analysis

Start Wireshark on the gateway's active Wi-Fi interface before each run and
save the original PCAPNG inside that run's evidence directory. Filter TCP
with `tcp.port == 5001`, MQTT with `tcp.port == 1883 && mqtt`, or Modbus with
`tcp.port == 5502`; on port 5502 use **Decode As → Modbus/TCP** if required.
Preserve original PCAPNG, evaluator `inspection.json`, `jobs.csv`, `events.csv`,
gateway/application logs, B serial logs, firmware SHA/commit, non-secret
menuconfig metadata and a short annotated screenshot showing ID correlation.
Protect MQTT captures: plaintext MQTT can expose credentials.
`inspection-output/` is locally ignored by Git; back it up separately and
select/redact submission evidence according to the course's requirements.

Report per-carrier **normal and fault runs separately**. For completed jobs,
use the evaluator's mean, median, P95, sample standard deviation and sample
count in milliseconds. Give completed/attempted/requested counts, unsuccessful
and unresolved counts, duplicate execution evidence, and recovery sample count
and time. Never assign latency zero to a missing job. Note that one recovery
sample is insufficient for a stable P95 or standard deviation.
The comparison CSV also carries duplicate and logical-recovery verification
flags, so an otherwise completed run cannot hide a failed fault check.
P95 uses inclusive linear interpolation over completed-job samples; standard
deviation is the sample statistic. With one sample, both are left blank.

After runs, use `python -B -m gateway.inspection.evaluate --analyze
<RUN_DIRS...> --analysis-output inspection-output/analysis-01` to create
`comparison.csv`, `latency.png` and `completion.png` in a new directory.
The latency plot includes completed jobs only; the companion table and
completion plot keep failed runs visible. Give every plot its units and sample
counts in the final report.

For overhead, define two directions: gateway→B request/QUERY and B→gateway
ACK/result/status (MQTT traverses broker in both legs). Capture IP/TCP, MQTT,
Modbus and application bytes separately; state whether connection setup,
heartbeats, polling, retransmissions and Wi-Fi link-layer headers are included.
Count **actual captured bytes** from PCAPNG for network overhead. The
evaluator's `send_application_bytes` and `receive_application_bytes` count
unframed JSON only and cannot stand in for network overhead. For MQTT,
distinguish gateway↔broker and broker↔B traffic, and document any visibility
gap if the capture interface misses a leg.

The capture helper reads original PCAPNG with TShark and writes one row per
run, traffic direction and capture interface. Pass the actual station/gateway
IPs and the locally installed TShark path:

```powershell
python -B -m gateway.inspection.capture_overhead inspection-output/tcp-normal-01 inspection-output/mqtt-normal-01 inspection-output/modbus-normal-01 --station-ip 172.20.10.3 --gateway-ip 172.20.10.11 --tshark D:\Wireshark\tshark.exe --output inspection-output/overhead-example.csv
```

The helper counts captured IPv4 traffic on the relevant port, including
setup, ACKs, retransmissions, heartbeats and polling. MQTT's gateway/broker
loopback leg must be captured separately from its Wi-Fi leg; the helper reports
both.

Capture B serial `resource heap_free`, `heap_min`, `heap_largest` and
`inspection_stack_min_bytes` during a full run. Compare the minimum free heap,
largest allocation block and stack low-water mark across carrier builds. These
are runtime values; the linked DRAM size from a build is a different measure.

## Decision and complete-system acceptance

Choose only after physical results are available. Compare measured latency,
variation, completion/recovery and capture overhead; separately discuss code
size, runtime memory, implementation complexity, broker dependency, Modbus
polling and industrial suitability. Label theoretical expectations as such.
Retain all three implementations as reproducible alternatives.

With the teammate, flash the chosen B image and start the production gateway
with matching `--inspection-protocol` and endpoint. Verify a batch with
production faster than inspection (queue fills under the selected full policy)
and one with inspection faster than production (queue near empty). Apply live
settings, compare B verdicts to captured results, test disconnect/recovery and
confirm safe closure. Only this complete-system run can establish production
integration; the standalone evaluator cannot.

The official brief requests source/configuration, diagrams, raw CSV, annotated
captures/logs, plots with units, justified protocol choices and a member-specific
contribution table. It does not state an AI-use disclosure rule; check the
course's current submission policy with the teaching team before filing.
