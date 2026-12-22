# ESP32 B inspection subsystem: implementation and physical evaluation

## Scope and principal finding

Custom TCP is recommended for the inspection link in the next complete-system
integration. In the matched standalone campaign, all 144 jobs completed with
correct identities and B-generated verdicts. Mean normal request-to-result
latency was 212.4 ms for TCP, 247.7 ms for MQTT QoS 1 and 970.8 ms for the
implemented Modbus mailbox. These observations support the choice for this
workload and hotspot; they do not establish universal protocol rankings.

This chapter reports actual inspection operations on ESP32 B. It is separate
from the team's six-profile Application Test Record benchmark on ESP32 A.
The standalone evidence does not prove A-to-gateway-to-B production integration.
Sources are the physical results [R1], carrier and station contracts [R2-R3],
reboot/readiness records [R4] and the checksummed raw-evidence index [R5].

## Architecture and responsibility

B is an ESP32 Wi-Fi station running an identified inspection application.
The gateway coordinates requests, operation deadlines, retries and bounded
reconciliation. B validates admission, freezes configuration at acceptance,
executes its software timer, calculates PASS/FAIL, and caches the result.
Carrier adapters move the same application envelope over TCP, MQTT or Modbus;
they do not decide the inspection verdict. The production gateway additionally
owns queueing and batch accounting, outside the standalone evaluator.

![Figure 1. Inspection architecture](inspection-report/architecture.svg)

The firmware entry point selects one carrier in menuconfig. The shared
application/protocol provides operation state, configuration validation,
duplicate history and terminal results. TCP framing, MQTT event handling or
Modbus mailbox handling supplies transport services. Resource logging records
heap and inspection-task stack margins. The gateway BClient and Controller
preserve immutable requests and validate reply scope, settings and timing.

## Application protocol and runtime configuration

Every request carries v=1, type, receiver boot_id, batch_id, positive run_no
and a cmd_id or job_id. INSPECT also carries part_id and config_version.
IDs are preserved across all carrier boundaries. boot_id identifies a station
boot; run_no fences the current run within that boot; batch_id identifies the
batch; part_id tracks the manufactured item. Transport attempt tokens and
Modbus transaction IDs are separate from these application identities.

| Request | Key fields beyond the envelope | Application effect |
|---|---|---|
| CONFIGURE | inspection_time_ms, N, K | Validate and apply runtime settings; confirm config_version |
| INSPECT | part_id, config_version | Freeze settings and execute the identified inspection |
| QUERY | target_id, query_no | Read existing operation status without executing it |
| RETIRE | target_id, part_id | Preserve a known outcome or fence safely unknown work |
| CLOSE | Current batch/run context | Close an idle scope and confirm closed=true |

Inspection duration is 1-600,000 integer milliseconds, N is 1-2,147,483,647,
K is a signed 32-bit integer, and part_id is a positive unsigned 32-bit value.
Boolean JSON values are not accepted as integers. B calculates FAIL when
(int64(part_id) + K) modulo N equals zero, otherwise PASS. The examiner's
configuration is delivered and acknowledged at runtime. No precomputed verdict
pattern, external inspection sensor or gateway-calculated replacement is used.

Busy configuration changes are rejected; they cannot change accepted work.
An idle runtime reconfiguration yields a new configuration version, while
previous results retain their frozen settings. The campaign's separate
configuration checks covered valid/invalid duration and rule values, duplicate
and conflicting command IDs, and changes to timing and N/K.

![Figure 2. Inspection application lifecycle](inspection-report/state-machine.svg)

Delivery, acceptance and completion are distinct. RECEIVED reports application
receipt; ACCEPTED reports valid admission; COMPLETED carries the explicit
matching result. Transport success can establish delivery but cannot establish
the verdict. Rejection is a technical/application decision, never a product FAIL.

![Figure 3. Normal communication sequence](inspection-report/normal-sequence.svg)

## Carrier implementations

Custom TCP uses a persistent one-owner connection on port 5001 and a four-byte
unsigned big-endian JSON byte length, followed by 1-1024 UTF-8 bytes. Stream
parsing handles partial and coalesced messages. A second client cannot displace
the owner. Malformed framing or untrustworthy envelopes close the connection.

MQTT uses QoS 1 non-retained application messages under
mct431/inspection/v1/b/. The gateway publishes request and subscribes to ack,
result and status. Receipt/acceptance use ack; completion/rejection use result;
heartbeat/progress use status. Separate station_b and gateway_inspection roles
have broker ACL permissions. QoS 1 can deliver duplicates, so B's application
history remains necessary. MQTT PUBACK is not inspection completion. Physical
tests used plaintext MQTT on the isolated lab network; they did not demonstrate
encrypted transport.

Modbus TCP uses port 5502, unit 1, FC16 writes and FC03 reads. This project
transports JSON as big-endian register bytes, padding an odd final byte.
Registers 0-2 stage an attempt token/length; 16-527 stage sequential data;
600-601 commit; 640-642 peek the oldest response; 656-1167 read pinned data;
1200-1201 consume with the matching token. Incomplete staging cannot commit.
The token/commit/read/consume handshake prevents partial or stale mailbox
contents from becoming a new application result. Successful FC16 is not work
completion. Polling and multiple transactions are included in measured latency.

## Reliability and accounting

The controller retransmits the same immutable request at most twice and uses
at most two QUERY recovery attempts. Receipt/acceptance/query windows are
1 s; completion allowance is configured inspection duration plus 2 s; the
independent absolute limit is configured duration plus 10 s. These are recorded
implementation policies, not universal protocol guarantees. Missing or expired
work becomes explicitly unresolved, not fabricated success.

B retains bounded boot/run-scoped RAM history: 64 job records, 16
configuration/closure records with a reserved closing slot, eight query
snapshots and a separate retirement pool. Capacity exhaustion refuses new
admission instead of evicting accepted evidence. Identical requests replay
progress or terminal results without another execution; changed contents under
an existing ID are rejected as a conflict. Reconnection resets transport state
while application history and accepted timers remain in RAM.

![Figure 4. Duplicate request handling](inspection-report/duplicate-sequence.svg)

Reply validation checks original job/part, boot, batch, run and configuration.
Stale scope cannot complete a current operation. A reboot changes boot_id and
loses RAM history; the gateway fences old requests and requires fresh readiness
and configuration. This is safe uncertainty handling, not persistent exactly-once
execution through arbitrary power loss.

## Experimental methodology and provenance

One ESP32 B and one gateway PC used the same iPhone hotspot on 22 December
2026. Each carrier had three normal repetitions and three controlled-fault
repetitions, eight jobs each. Settings were inspection 100 ms, N=3 and K=-1,
with the same retry/deadline policy. Distinct images were flashed before each
carrier's earlier experiment. The campaign was not repeated for this chapter.

Each fault run replayed completed part 2 and closed/reopened the gateway link
after part 5 acceptance, with a 50 ms pause. This is logical reconnection,
not Wi-Fi disassociation, broker outage or reboot. A valid recovery sample
requires the original job's matching completion after reconnection.

Latency uses one gateway monotonic clock from request to B application outcome
and includes the configured inspection duration. P95 uses inclusive linear
interpolation; SD is sample standard deviation. Normal and fault observations
remain separate. Jobs are repeated observations on one board/network; no
independent-site, confidence-interval or universal performance claim is made.

The acquisition source baseline is 48a100464248a06ed475f6c53f418c98cade1b4c.
The dirty flag came from an unrelated editor setting, as documented in [R1].
Firmware hashes identify each measured image. Later analysis/report commits
do not replace the acquisition identity. Original PCAPNG/serial files remain
in the separate access-controlled backup; redacted extracts are shared.

## Normal and controlled-fault results

| Carrier | Condition | Completed | Mean ms | Median ms | P95 ms | SD ms |
|---|---|---:|---:|---:|---:|---:|
| TCP | Normal | 24/24 | 212.4 | 207.3 | 307.9 | 44.6 |
| MQTT QoS 1 | Normal | 24/24 | 247.7 | 242.3 | 361.1 | 84.8 |
| Modbus TCP | Normal | 24/24 | 970.8 | 922.0 | 1088.0 | 229.2 |
| TCP | Fault | 24/24 | 466.2 | 202.1 | 2344.1 | 736.6 |
| MQTT QoS 1 | Fault | 24/24 | 502.1 | 248.7 | 2340.4 | 704.0 |
| Modbus TCP | Fault | 24/24 | 1211.3 | 926.7 | 3504.1 | 898.4 |

![Figure 5. Completed-job latency by carrier and condition](inspection-report/latency.png)

All 144 selected jobs completed with correct verdicts and matching scope.
Each selected fault run verified duplicate suppression and original-job
recovery. Mean logical interruption-to-completion was 2270.5 ms for TCP,
2206.3 ms for MQTT and 2780.0 ms for Modbus, with only three recoveries per
carrier. MQTT's slightly lower observed recovery mean does not establish a
stable recovery advantage from three samples.

![Figure 6. Individual logical recovery observations](inspection-report/logical-recovery.png)

The preserved extra tcp-fault-03 completed eight jobs, but its target finished
before the planned interruption. It failed the recovery criterion and is
visible in the all-attempts plot. tcp-fault-04 is the valid replacement.
Matched comparison counts are 144 jobs/18 runs; all timed attempts total
152 jobs/19 runs. Configuration and subsequent reboot jobs are separate.

![Figure 7. All timed attempts with failed fault criterion visible](inspection-report/all-attempts-completion.png)

## Captured traffic and runtime resources

Traffic analysis sums actual captured IPv4 lengths on the carrier port,
including TCP/IP headers, setup, ACKs, retransmissions, heartbeat, polling and
idle traffic in fixed 15 s normal/22 s fault windows. It excludes Wi-Fi link
headers and other ports. The following normal totals cover 24 jobs per carrier.

| Carrier | Total captured IP bytes | IP bytes per completed job | Scope |
|---|---:|---:|---|
| TCP | 47,446 | 1,977 | Gateway-B |
| MQTT QoS 1 | 159,117 | 6,630 | Both broker hops |
| Modbus TCP | 131,868 | 5,495 | Gateway-B |

MQTT's Wi-Fi leg was 89,189 bytes; its gateway/broker local leg was 69,928.
Summing both represents two hops, not one radio hop. Four MQTT captures
reported one flushed Wi-Fi packet each at capture stop, making those observed
totals lower bounds. These figures are capture-window traffic, not pure
per-message overhead. JSON application lengths are a separate measure.

| Carrier | Image bytes | Min free heap B | Min heap watermark B | Min largest block B | Min task stack free B |
|---|---:|---:|---:|---:|---:|
| TCP | 805,536 | 105,388 | 100,236 | 102,400 | 4,884 |
| MQTT QoS 1 | 806,816 | 101,488 | 96,384 | 98,304 | 2,548 |
| Modbus TCP | 806,240 | 95,572 | 92,444 | 90,112 | 4,528 |

Resource values are minima of logged observations over the six selected runs
per carrier. They are workload-specific runtime observations, not linked RAM,
continuous worst-case guarantees or stress-test certification.

## Physical reboot recovery

Subsequent custom TCP experiments physically reset B while idle and after
actual inspection acceptance. Both complete recorded trials passed [R4].
The accepted inspection used 360,000 ms so it could not naturally finish
before the manual reset; its original outcome remained UNRESOLVED with a
changed boot. A fresh configuration/job completed correctly, replay preserved
execution count 1 to 1, scope closure completed and B returned idle/closed.

![Figure 8. Reboot fencing and fresh work](inspection-report/reboot-sequence.svg)

An earlier idle acquisition had a post-acquisition report-export failure; its
raw evidence is retained. An earlier accepted-job attempt missed the action
window and is retained as failed, not silently replaced. Later successful
trials are separately identified. Button-press time was not instrumented;
gateway loss/new-boot/readiness observations are not precise reset-duration
measurements. These are B-only results, not complete production-system recovery.

## Protocol selection and limits

Select custom TCP for integration because it had the lowest observed normal
latency and variability, lowest captured traffic in this setup, no broker
dependency, and correct duplicate/logical-recovery behavior. Its framing and
application state machine require project-specific maintenance. MQTT offers
pub/sub decoupling and broker access control but adds operational dependencies
and a second traffic hop. Modbus provides an industrial register interface,
but this JSON-mailbox implementation's polling and transactions produced
higher measured latency. These are implementation/task trade-offs.

Software verification is separate: 20 gateway and 54 station tests passed in
the latest readiness work. Native C/localhost fixtures check contracts and
stale identities; compilation and software tests do not prove physical Wi-Fi
loss, power-loss persistence or full-system correctness.

Only an iPhone hotspot is currently available, so isolated B Wi-Fi loss and
same-boot restoration remain blocked; a controllable AP is needed [R6].
Modbus stalls beyond its idle timeout remain unverified. Joint queue behavior,
operator lease/security and Production/Benchmark transitions require A and
the J01-J12 procedure [R7]. Sleep and OTA are separate unimplemented designs.

Original packet hashes and frame references support the annotated extracts.
GUI screenshot collection is still blocked by the desktop automation runtime;
TShark-rendered extracts are labelled correctly and are not GUI screenshots.
No experiment was repeated to improve presentation. The final protocol choice
must be confirmed by the complete A-gateway-B integration before task sign-off.

## References and evidence

- [R1: Physical comparison results](inspection-physical-results.md), with firmware hashes and acquisition limits.
- [R2: Carrier contracts](inspection-carriers.md), with MQTT topics and Modbus registers.
- [R3: Station/application contract](station-protocol.md), with IDs, limits, stages and recovery.
- [R4: Integration readiness and physical reboot records](inspection-integration-readiness.md).
- [R5: Final evidence index](inspection-evidence/EVIDENCE-INDEX.md), archive checksum and internal per-file manifest.
- [R6: Isolated Wi-Fi feasibility](inspection-wifi-feasibility.md).
- [R7: Joint acceptance checklist](inspection-integration-checklist.md).
