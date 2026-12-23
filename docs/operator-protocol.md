# Operator HTTP/WebSocket contract

Implemented Milestone 1 contract. Use the root README for physical setup and
launch commands; use [Testing](testing.md) for current verification status.
The assignment PDF is authoritative; the team guide is a proposal.

## Jobs, the same batch, and a new batch

| Control | Current individual station jobs | Remaining work | Batch identity |
| --- | --- | --- | --- |
| Start | Configure both stations before dispatch | New target and queue policy | New batch and fresh durable part numbers |
| Pause | Already submitted work remains owned by its controller; accepted jobs finish | No new A or B dispatch; queued parts retained | Same batch |
| Resume | Requires fresh original-boot/current-run evidence and no unfenced uncertainty | Continues remaining original target | Same batch, IDs and results retained |
| Stop | Finish current jobs, then bounded recovery and confirmed scope closure | Does not inspect waiting inventory or start dependent work | Ends old batch; another Start creates a new one |
| Screen loss | Current accepted jobs finish | Automatic dispatch pause after lease expires | Explicit Resume after resynchronization |

Pause completion confirms dispatch gates, not that current station jobs have
already finished. Stop is not an emergency cancellation. If closure cannot
be established, the gateway retains Fault and exposes recovery. PASS/FAIL
counts always remain actual confirmed B results. Missing work is automatically
reported as INCOMPLETE, alongside unresolved, not-started and not-inspected
counts; these categories can overlap and must not be summed as disjoint totals.

While Start applies settings, status remains Idle with `control_pending:start`
and a "Starting: applying settings" explanation. Batch identity, totals, parts,
settings and queue remain the last coherent idle view until both stations
confirm; no work dispatches during this wait. Successful configuration publishes
the new batch together. A failed or expired configuration exposes Fault and
requires recovery. This pending control is not a fifth operating state.

Normal automatic closure remains Running with `control_pending:completing_batch`
("Closing batch") until both station closures are confirmed. A's ending gate
and B's paused dispatcher prevent any new jobs during closure. A normal Stop
holds Paused/Stopping while existing work finishes; it enters recovery only
when unresolved work actually requires it. Neither ordinary wait manufactures
a Fault. Closure failure, disconnection, or conflicting evidence still exposes
Fault, retains results and prevents a new Start until explicit recovery.

During Stop, a completed job may precede the next idle heartbeat; the gateway
waits within the existing bounded idle-confirmation window. An error retained
from an earlier B connection must not be mistaken for a current transport
failure after a validated same-boot greeting. The transport clears that old
error on the valid greeting, while real failures and new boots remain visible.

While Paused and both stations are fresh/idle in the current run, Apply settings
confirms identified configurations on both stations before Resume. Past jobs
and their verdicts retain frozen settings. Queued jobs not yet submitted to B
use the updated rule/timing. A partial configuration failure holds Fault;
it never silently resumes. Continue is also blocked after a partial
configuration change; end this batch before starting work under newly confirmed
settings. Batch target, capacity and full policy remain fixed.
The examiner can initially choose batch size 1-64, times 1-600000 ms, N from
1 to 2147483647, K from -2147483648 to 2147483647, capacity 1-64, and Wait/Fault.

## Mutations and correlation

All controls use HTTP POST `/api/{action}` with JSON, up to 4096 bytes.
Actions: `start`, `pause`, `resume`, `stop`, `configure`, `reconcile`,
`continue`, `recover_a`, `recover_b`, `close_orphans`, `mode_benchmark`,
`mode_production`, `benchmark_start`.

Every request has exactly `schema_version:1`, `gateway_id`, `operator_id`,
`cmd_id`, plus the fields below. IDs use `[A-Za-z0-9_:-]`, length 1-96.

| Action | Additional fields |
| --- | --- |
| start | batch_size, production_time_ms, inspection_time_ms, N, K, queue_capacity, full_policy (`block` or `fault`) |
| configure | batch_id, batch_size (unchanged), production_time_ms, inspection_time_ms, N, K |
| mode_benchmark, mode_production | No additional fields |
| benchmark_start | profile, payload_size, rate, messages, optional condition (`normal` by default or `controlled-fault`) |
| All other actions | batch_id (null for close_orphans without a gateway-owned batch) |

The browser issues action/issuer/random-session/per-action-counter identities.
The gateway registers a request before reporting receipt. A matching HTTP 202
ack has schema_version, gateway_id, cmd_id, command, accepted:true,
phase:accepted, message, completion_window_ms. Acceptance is separate from
completion and Start completion is separate from batch completion. Registered
rejections retain the original identity and ack. Invalid envelope, stale boot,
missing controller lease and identity conflicts may be rejected before admission.

Same ID and contents return the cached ack without execution. Changed contents
or action under the same ID return ID_CONFLICT. Read-only GET
`/api/commands/{cmd_id}` returns the current phase/result and observed local
received_at, accepted_at, completed_at, absolute_at timestamps (gateway-loop
monotonic seconds; they are not wall-clock times or station ACK timestamps).
Phases are received, accepted, completed, rejected and unresolved. A failed
accepted workflow becomes unresolved/Fault, never a fabricated pre-execution
rejection. Recent 100 results are in snapshots; all admitted IDs are retained
for this gateway boot, with a 10000-record admission bound and no eviction.

The browser sends at most twice, with identical serialized contents, each
response window at most four seconds and an absolute send limit of 8.5 seconds.
Reload does not replay saved mutations. Exhaustion uses read-only lookup.
Server controls have immutable finite completion limits: 35 seconds normally,
65 for Continue/old-scope closure, and maximum configured station duration plus
90 seconds for Stop. Progress and lookups do not renew original budgets.
Underlying station operations keep the approved three-stage bounded controller.

The browser's standard controlled-fault preset requires at least seven
messages. It uses the existing omission, corrupt-after-CRC, cloned-response
and adapter-reconnect plan. The gateway retains the measured results and
exports summary, request, event and manifest files. The browser disables
conflicting commands while a run is pending. Custom fault sequence targets,
wire duplication and campaign orchestration are CLI features.

## Full status and operator liveness

GET `/api/status` and WebSocket `/ws/status` publish the same complete status
schema. WebSocket emits approximately every 200 ms; it does not carry controls.
Browser reconnect performs GET synchronization, orders buffered newer snapshots,
rejects duplicate/older sequence numbers under one boot, and freezes stale data.
There is no optimistic work completion or client-calculated verdict.

Snapshots include gateway_id/status_seq, simulation, Idle/Running/Paused/Fault,
fault reason, applied settings, batch identity/target/outcome/elapsed_ms,
confirmed counters, actual assigned parts and immutable result evidence,
queue inventory/capacity/reservations, A/B freshness/busy/phase/estimated remaining
time/boot, recent command results, pending control, recovery and edit readiness.
Unassigned target slots have no fabricated part ID. A countdown reaching zero
only displays "Awaiting gateway completion"; it never changes counters.

After each advancing valid snapshot, the browser sends only:

```json
{"type":"alive","operator_id":"OP-example","gateway_id":"GW-example","status_seq":12}
```

One operator lease owns controls; other panels can view. The initial lease is
five seconds (`--operator-stale-seconds`); duplicate sequence acknowledgements
do not renew it. Browser data becomes stale after 3.5 seconds without an
advancing snapshot. Lease expiry gates new work and reconnect never resumes
it automatically. These are initial engineering values pending hardware tests.
Browser controls and WebSocket enforce same origin. The broker authenticates
the MQTT path separately. The server uses one process, without reload or
multiple workers that could create competing device owners.

## Authenticated MQTT path

The production broker authenticates the operator and gateway accounts and uses
topic ACLs to authorize their directions. The gateway subscribes to live QoS 1
commands and liveness, checks the configured MQTT operator identity, and
passes commands to the same registry and controlling-operator lease used by
HTTP and WebSocket. The gateway publishes receipt, admission ACK and terminal
result on separate topics. An MQTT PUBACK acknowledges transport only.

The lease identifies a logical operator. Connections sharing the configured
MQTT operator account and operator ID act as the same controller. A distinct
HTTP or WebSocket operator competes for the lease. On disconnect, ownership
expires after the liveness interval. A reconnection does not resume dispatch.

For the isolated lab configuration, keep credentials and original packet
captures private. MQTT authentication over plain TCP exposes credentials to
packet capture, so use credential-free extracts for shared evidence. See
[Integrated production verification](production-integration.md) for broker
settings, commands and hardware acceptance boundaries.

## Recovery, history and evidence

Check results uses identified read-only station lookup. Continue remaining
requires fresh same-boot/current-run idle evidence and approved per-job
retirement/fencing before reuse. Unknown work never becomes FAIL or replacement
work. End incomplete batch performs the Stop workflow. Recover restarted A/B
explicitly binds a proven different idle boot; close an open old batch before
Start. If the batch was already ended, idle reboot recovery preserves its
report and enables the next new Start without reopening that old batch.

A gateway restart creates a new gateway identity and does not replay old HTTP
requests or restore execution automatically. Retained station runs appear as
Fault, with explicit Close old station runs available only when both stations
are fresh/idle. Closing these scopes does not reconstruct missing old results.
The new session's empty batch is not a claim that the previous batch completed.
Keep the same SQLite state file: durable numeric part allocation and detailed
request/outcome/accounting/control events survive. Do not delete it to bypass
recovery. The selected batch report and optional browser-message download supplement
this ledger. The integrated launcher records identified application observations
in SQLite and raw A serial TX/RX hex in a separate off-loop bounded writer. Raw RX entries are chunks;
serial_tx means the port write completed, not an inferred receiver ACK. Capture
errors/drops are exposed in status and stderr; capture never decides job outcomes.
The JSONL does not replace required Wireshark network captures.

Batch History uses read-only `GET /api/history?offset=0&limit=20` and
`GET /api/history/{batch_id}`. `?download=true` adds the `batch-N.json` attachment
name. Limits are 1..100 and offset is nonnegative. Reports have schema version 2;
the live status/command protocol remains version 1 with optional display fields.
Full IDs remain authoritative; persistent display aliases and batch numbers are
allocated in the same database and retained across gateway restarts. A report
keeps original requests, frozen settings, observed stages, results and recovery
queries. Missing original ACK observations stay absent. History is read-only;
it is not execution recovery.
