# Joint mandatory-system acceptance checklist

This is an executable acceptance procedure, not a record of passed physical
integration. Keep a new evidence directory for every attempt and record PASS,
FAIL, BLOCKED or NOT RUN against each row. Never relabel a failed attempt.
The standalone baseline is 144 matched jobs over 18 runs; the preserved extra
TCP attempt makes 152 jobs over 19 runs. New resilience and integration jobs
belong to separate evidence sets.

## Ownership and prerequisites

Inspection member: B firmware, TCP adapter, B evidence and inspection recovery.
Other member: A image, ATR audit, operator service/security, mode control and
integration coordination. Joint: physical fault timing, end-to-end accounting
and final report. No branch merge is authorized by this checklist.

1. Finish or explicitly close any old run and stop all gateway/evaluator/serial
   monitor processes. Do not delete the production database to clear a fault.
2. Record both branch heads and their merge base. The reviewed inspection and
   physical-validation branches share `376df13370d8f9c1081b8936aeb52d77695a2b39`.
   Recheck after the other member finishes the ATR measurement audit. Do not
   overwrite their MQTT/Modbus benchmark changes. Review dependencies in
   `gateway/mqtt_session.py`, shared station code and operator clients before
   any later authorized integration merge.
3. Identify A and B individually. Recheck COM ports and hotspot leases. Do not
   use B's port as A's serial production connection. Keep the operator and
   gateway online while faulting B only.
4. A must have the integrated production/benchmark image and be in Production
   mode. B must have custom TCP on 5001, diagnostic echo off, resource logs on.
   B's known measured image SHA-256 is
   `4a51c580077b3a424165769fa146cebcd014f38bb1ff4b4bf623776b1f8adfea`.
   Verify the flashed image/provenance; a local BIN hash alone does not read back
   the running image. Do not include BIN/sdkconfig files in the shared package.
5. Use Python 3.11 and the pinned root requirements. Native B fixtures use
   Visual Studio 2022 Build Tools, C/C++ tools and a Windows SDK:
   `C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat`.
   Set `B_VCVARS64` to an alternative installed path. The application/TCP/mailbox
   fixture creates an absolute temporary compile.cmd, calls vcvars64 and runs
   cl; the application/TCP harnesses link ws2_32.lib and bcrypt.lib.
6. The A native launcher `stations/production/tests/test_integrated.py` still
   hard-codes a Visual Studio Community vcvars path and invokes relative
   compile.cmd. The full operator test suite imports it. Coordinate its repair
   with the A/integration owner; B_VCVARS64 does not fix that A launcher.
7. Run the two inspection suites and the integration owner's relevant checks.
   Passing B native fixtures does not imply the A/operator suites passed.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s gateway/inspection/tests -p 'test_*.py'
.\.venv\Scripts\python.exe -B -m unittest discover -s stations/inspection/tests -p 'test_*.py'
```

## Local configuration to recreate

Use a private copy of `docs/examples/mosquitto-production.conf` and its ACL.
Configure a listener on the integration host's current LAN address, anonymous
access disabled, the private password-file path, and the four documented
roles. B's TCP path needs no MQTT broker. Operator MQTT does need the broker.
Keep operator credentials outside Git; set
`MCT431_OPERATOR_GATEWAY_USERNAME` and `MCT431_OPERATOR_GATEWAY_PASSWORD` in
the launch process. The operator client's separate variables use
`MCT431_OPERATOR_USERNAME` and `MCT431_OPERATOR_PASSWORD`. Never paste their
values into reports. Transfer secrets separately from the evidence archive.

When benchmarking is enabled, use the benchmark broker endpoint/port agreed
with the A owner (the integration guide uses 1884). It has a distinct namespace
and configuration from production MQTT. HTTP/WebSocket remain on 8080.
Recreate B Wi-Fi settings locally only if rebuilding; current TCP B credentials
are already in the flashed image. Obtain hotspot settings privately.

## Start the complete system

Run from the integration checkout after the correct branch contents have been
agreed. Replace all placeholders using live discovery, not historical values.
Choose a new RUN_DIR for each attempt. Retain the same database during that
attempt, including gateway restart recovery tests.

```powershell
$runDir = 'inspection-output/integration-01'
New-Item -ItemType Directory -Path $runDir -ErrorAction Stop | Out-Null
.\.venv\Scripts\python.exe -B -m gateway.operator <A_COM> <B_IP> --inspection-protocol tcp --inspection-port 5001 --host <GATEWAY_IP> --operator-mqtt-host <BROKER_IP> --benchmark-output "$runDir/benchmark" --benchmark-station-host <A_IP> --benchmark-broker-host <BENCHMARK_BROKER_IP> --benchmark-broker-port 1884 --state-file "$runDir/production.sqlite3" --serial-trace "$runDir/a-serial.jsonl" 2>&1 | Tee-Object "$runDir/gateway.log"
```

Open `http://<GATEWAY_IP>:8080/` on the operator PC. Require a fresh operator
lease, A/B readiness, no open old scopes and Idle before starting. Record B's
boot ID and A's boot/mode. Keep a B serial logger at 115200 without another
serial monitor. A's port belongs exclusively to the gateway. Never start the
standalone inspection evaluator while production owns B.

Capture TCP 5001 and HTTP/WebSocket 8080. Operator MQTT 1883 captures may contain
credentials; protect originals and share only reviewed redacted extracts.
Mode/benchmark pilot evidence needs the A owner's relevant benchmark ports.

## Ordered joint tests (both ESP32 boards required)

| ID | Procedure | Exact pass criteria | Evidence |
|---|---|---|---|
| J01 | Six parts, production 100 ms, inspection 250 ms, N=3 K=-1, queue capacity 1, block. | No queue/reservation overflow; production waits for capacity; all six distinct parts produced and inspected once; four PASS/two FAIL; both scopes close and system returns ready Idle. If queue-full blocking was not observed, record that coverage gap and repeat with a larger timing separation. | Settings, queue-full/block screenshot, full batch JSON, original TCP/serial/log/DB. |
| J02 | Six parts, production 250 ms, inspection 100 ms, same rule/capacity/policy. | Queue drains between parts or stays near empty; six complete, four PASS/two FAIL; no false queue fault; both stations ready after closure. | Settings, queue observations, batch JSON and matching packets. |
| J03 | Select supported full policy fault, capacity 1; use enough parts and slow inspection to reach full capacity. | When capacity would be exceeded, no over-allocation; explicit Fault blocks new dispatch. Already owned work is reconciled; report is honest if incomplete. No requirement to finish six parts after the intentional fault. | Fault screenshot, reservation/queue log, terminal accounting and explicit recovery actions. |
| J04 | Use long enough jobs to Pause before batch ends; let accepted work finish, then Apply settings while paused/idle and Resume. Change production/inspection timing and N/K. | Same batch retained; no new dispatch during pause; identified configurations confirmed on A/B; queued unsubmitted work uses new settings; earlier accepted jobs retain frozen settings; verdict checked per actual part ID/config version. | Before/after settings, command stages, packet IDs, per-job settings in report. |
| J05 | Pause/Resume another active batch; then Stop with accepted and queued work. | Pause/Resume are distinct completed controls. Stop finishes/reconciles owned work, does not inspect waiting inventory, closes scopes or explicitly retains Fault. Incomplete work is not invented PASS/FAIL. A new Start receives a new batch and fresh part IDs. | Control results, counters, queue inventory and stopped/new batch reports. |
| J06 | Integration owner submits the identical operator command twice with the same ID; also retries an inspection job using its original ID through a reserved test fixture, never a competing live B client. | One command effect/job execution; same result for duplicate; changed content under same ID rejected; unchanged counters except original execution. | Command registry, original IDs, B execution counts, relevant software/native regression evidence. |
| J07 | Integration owner exercises stale gateway command and stale B boot/run/batch/job result evidence in fixtures. If exercised physically, use a controlled integration harness. | Stale input cannot complete a current operation or trigger new work; previous confirmed outcome retained; uncertainty enters safe accounting. Never corrupt the live capture or manufacture a packet as physical evidence. | Rejection log and fixture report clearly labelled software/physical. |
| J08 | While running a slow batch, close the controlling browser/client, leaving the LAN up; wait past configured lease (default 5 s). Reconnect. | New dispatch pauses after lease expiry; accepted work remains owned; reconnection synchronizes status without automatic Resume. Explicit Resume continues same batch only when safe. | Time-correlated lease/status log, pause screenshot, command/result and batch accounting. |
| J09 | With both members ready, reset B once while idle, then in a separate long accepted inspection. | Changed B boot detected, no automatic replay into new boot, interrupted job unresolved unless genuinely completed before reset; use explicit Recover B and close old batch as required. Then a new correctly configured batch succeeds. | Before/after boot, accepted timestamp, raw serial reset, original job disposition, recovery actions, fresh batch report. |
| J10 | Disconnect only B from Wi-Fi while idle and after acceptance, restoring it without resetting B or disrupting operator/gateway. | Same B boot, gateway detects stale/disconnected station and safely gates work; matching old work can be recovered with bounded QUERY or remains explicitly unresolved. No duplicate execution. Fresh work succeeds after explicit reconciliation/readiness. | B Wi-Fi disconnection/reassociation logs, connection timings, scope IDs, execution counters. BLOCKED on current iPhone setup: isolated B disconnect is unavailable. |
| J11 | While a batch is active request Benchmark; later finish/close scopes, enter Benchmark, run a small already-supported pilot, return to Production and start a fresh batch. | Busy switch refused; production refused in Benchmark; no concurrent UART ownership; mode transition confirms fresh A boot/mode; Production readiness restored before new batch. Do not repeat the full ATR campaign. | Mode screenshots, A serial trace, transition/control results, pilot manifest, fresh batch report. |
| J12 | Exercise operator MQTT valid, malformed, wrong-credential and unauthorized-topic commands with the operator owner. | Authorized controls have receipt/acceptance/result; malformed input logged/rejected; broker denies unauthorized role before execution; existing HTTP/WebSocket still work. | Redacted extracts, gateway rejection log, broker denial log, unchanged production counters. |

Durable part numbering does not necessarily restart at 1. Any six consecutive
part IDs under N=3 K=-1 give two FAIL, but runtime rule changes require checking
each actual part ID against its frozen configuration. Do not infer pass/fail
from GUI position. Stop/fault/unresolved categories may overlap; do not sum
them as disjoint totals.

## Independent B tests and fault handling

The inspection member can perform configuration checks, standalone B reboot
tests, duplicate protection, and software stale-result checks without A.
Use `gateway.inspection.resilience` and [the readiness record](inspection-integration-readiness.md).
The CLI prints RESET_B_NOW only after recording the baseline or actual job
acceptance. Press B EN/RESET once, never BOOT or the hotspot reset. It preserves
failed/manual-timeout attempts and never labels a reboot as Wi-Fi loss.

Reproduce only the required reboot scenarios, not the completed carrier matrix.
Run `dumpcap -D` to choose the current Wi-Fi interface. Replace placeholders
and choose unused output directories before executing these commands:

```powershell
.\.venv\Scripts\python.exe -B -m gateway.inspection.resilience --physical --scenario idle-reboot --action-timeout 300 --inspection-ms 360000 --host <B_IP> --serial-port <B_COM> --firmware-sha256 <VERIFIED_IMAGE_SHA256> --dumpcap <DUMPCAP_EXE> --capture-interface <WIFI_INTERFACE_ID> --output inspection-output/resilience/idle-reboot-01
.\.venv\Scripts\python.exe -B -m gateway.inspection.resilience --physical --scenario accepted-reboot --action-timeout 300 --inspection-ms 360000 --host <B_IP> --serial-port <B_COM> --firmware-sha256 <VERIFIED_IMAGE_SHA256> --dumpcap <DUMPCAP_EXE> --capture-interface <WIFI_INTERFACE_ID> --output inspection-output/resilience/accepted-reboot-01
```

The fixture must own B exclusively. Each command waits for RESET_B_NOW, and
requires a human to press EN/RESET once within the action window. Read
resilience.json, checks.csv, events.jsonl, capture.pcapng and b-serial.log.
Exit 0 requires all scenario safety checks; exit 1 retains failed outcomes.
After an expired action window, inspect the recorded state and reconcile or
close any original run before another trial. Do not reset after the window
and call it a successful fault sample.

If a test fails: retain all evidence, stop new dispatch, record exact current
station/boot/scope, reconcile known work, and use the documented explicit
recovery controls. Do not clear SQLite, alter IDs or overwrite verdicts to make
the next attempt pass. Scope closures and fresh readiness are acceptance gates.

## Final evidence and sign-off

For each J-row record: attempt ID, tester, UTC start/end, branch/commit, image
IDs, endpoint map, actual parameters, expected/observed behavior, PASS/FAIL/
BLOCKED/NOT RUN, evidence paths and unresolved issues. Preserve all failed
attempts. Take a stopped-session SQLite/serial copy; keep originals separately
from annotated/redacted submission extracts.

Inspection may be called integrated only after the actual A-gateway-B tests
pass their required gates or limitations are explicitly accepted by the course
requirements. The other member's ATR audit and final recommendations remain
separate deliverables. Complete the combined diagrams, plots with units,
message/topic/register specs, setup instructions, contribution table and live
demonstration. Check any separate instructor AI-use policy before submission.
