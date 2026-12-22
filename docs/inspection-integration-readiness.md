# Inspection integration readiness record

Checkpoint review and standalone resilience follow-up: 22 December 2026 UTC.

**Verdict: conditionally ready for joint mandatory-system integration using
custom TCP. Complete-system physical validation is pending.** Isolated B Wi-Fi
loss is blocked by the current network's inability to disconnect only B.

## Checkpoint and compatibility

The user's OneDrive checkout remains on `milestone2/inspection-migration` at
`082a695`, with an unrelated `.vscode/settings.json` change preserved. Work was
performed in a separate checkout of the same inspection branch starting at
remote head `7ad85aa`. No merge or main/other-member branch change was made.
The other member's `milestone2/physical-validation` was fetched at `f8e5921`.
The shared baseline is `376df13370d8f9c1081b8936aeb52d77695a2b39`.
Their post-baseline changes concern benchmark MQTT/Modbus drivers, tests and
benchmark documentation. Inspection follow-up adds inspection tools, tests and
documentation; it does not change their benchmark drivers or shared MQTT code.
Recheck heads after their ongoing audit before any separately coordinated merge.

The original measured inspection source baseline is
`48a100464248a06ed475f6c53f418c98cade1b4c`; `082a695` documents its physical
results, and `7ad85aa` adds the planning handover. Preserve that distinction.
Fixture commits in this follow-up are `485b431`, `ee69dcf` and `ffb1bd8`.
Each successful reboot JSON records its exact gateway commit, dirty flag and
fixture-file SHA-256. No B firmware code or binary was changed in this follow-up.

## Retained physical comparison baseline

No carrier campaign was repeated. The local 19 timed reports are audited by the
packaging command, with unchanged originals copied to a private backup:

- 18 selected runs, 144/144 completed jobs; all three carriers and both conditions.
- The extra `tcp-fault-03` completed its eight jobs but missed the recovery
  criterion. It stays visible: all attempts total 152 jobs across 19 runs.
- Three ten-check configuration reports are included separately from timed jobs.
- Normal mean request-to-result latency: TCP 212.4 ms, MQTT 247.7 ms,
  Modbus 970.8 ms. These include the configured 100 ms inspection duration.
- Custom TCP remains the measured recommendation for joint integration.

Existing limits remain: hotspot/workload specificity; only three selected
logical recoveries per carrier; MQTT two-hop capture accounting and four
captures with one flushed Wi-Fi packet each; Modbus long event-loop stall
unverified; no claim of durable duplicate history through power loss.

## Physical reboot follow-up

Both successful trials used the unchanged custom TCP image, B at
`172.20.10.3:5001`, serial COM3 at 115200, and the gateway Wi-Fi interface.
These endpoints were rediscovered, not assumed. Only COM3 was enumerated.
The local 805,536-byte BIN SHA-256 matches the measured TCP image:
`4a51c580077b3a424165769fa146cebcd014f38bb1ff4b4bf623776b1f8adfea`.
This verifies the local image/provenance plus the reported flashed state; it is
not an independent flash read-back. Serial startup and application behavior
were captured. The user physically pressed B EN/RESET; the fixture never
reset the hotspot, flashed a board or disabled the gateway/operator network.

| Attempt | Result | Evidence and interpretation |
|---|---|---|
| `idle-reboot-01` | Acquisition retained; report export failed | Boot changed `9eddae6a1c89109929f3e21bffc0dd6e` -> `df271b85654b9323d577ed3b628bf50d`; raw events show fresh job, duplicate result, execution count 1 and scope closure. A Git ownership/provenance error occurred after acquisition and before JSON export. Preserve originals; do not label it an automated report PASS. |
| `accepted-reboot-01` | Failed manual-action window | No new boot observed during the 150 s window. Original controller was cancelled without a terminal outcome; scope cleanup reported BUSY. A subsequent reconciliation saw a different boot, leaving the old job unresolved. It does not establish correctly timed accepted-job reboot recovery. |
| `accepted-reboot-02` | PASS | Accepted original job, then changed boot `648a969b2441475320feeee72144736f` -> `77e14904b9365c08566bd7d99a6ad3d3`. Original outcome UNRESOLVED, reason "ESP32 B restarted; old operations cannot be replayed". Old immutable request fenced at gateway; fresh configuration/job completed with correct PASS; duplicate execution count stayed 1 -> 1; scope closed; fresh idle/closed heartbeat. |
| `idle-reboot-02` | PASS | Boot `77e14904b9365c08566bd7d99a6ad3d3` -> `8e09565012c61677bed3410e1aa8fb33`; new idle/closed boot, stale request fenced, fresh correctly configured job completed, duplicate count 1 -> 1, scope closed and readiness confirmed. |

Successful trials used a 300 s manual-action window and a 360,000 ms accepted
inspection duration so the reset could occur after actual ACCEPTED and before
natural completion. Fresh post-reboot inspection duration was 100 ms, N=3 K=-1,
part 2 (PASS). These are resilience jobs, not additions to the 144/152 counts.
The final observed B boot is `8e09565012c61677bed3410e1aa8fb33`, idle, with
run 1 closed, one retained executed job and execution count 1. Recheck live
readiness before integration.

The fixture journals gateway-local monotonic and UTC observations, original
requests/outcomes, boot/run/batch/job identities, received/accepted/completed
messages, retry/query evidence and readiness. Raw serial and TCP captures are
retained. Exact physical button-press time was not instrumented; connection
loss/staleness detection and new-boot/ready observation times are available.
Do not present their difference as a precisely instrumented reset duration.
Old-boot request replay is fenced at the gateway; arbitrary stale result
injection is a separate software regression, not fabricated on-wire evidence.

**Wi-Fi-loss tests: BLOCKED, not passed.** The user can reset B but cannot
disconnect only B from this hotspot. Turning off the shared hotspot would also
interrupt gateway/operator networking, violating the experiment constraint.
Idle Wi-Fi loss, accepted-job Wi-Fi loss, restoration without reboot and fresh
work after that same-boot restoration require a controllable AP/router later.
No logical TCP reconnection or EN reset substitutes for these tests.

## Reproduced software results

| Check | Actual result | Boundary |
|---|---|---|
| Gateway inspection discovery | 20 passed, 9.711 s | Existing 11 tests plus reboot/provenance/stale-response/packaging checks; native mailbox compiled and ran. |
| Station inspection discovery | 54 passed, 38.518 s | Native C application/TCP and scripted controller tests, no skips. |
| New fixture/package focused tests | 9 passed, 0.201 s | Included in the final gateway total; not an additional 9 independent tests. |

The stale-response regression bypasses routing and injects wrong boot, batch,
run, job and part identity into the active queue. None can complete its current
operation. The fixture report-export issue now has a regression: failed Git
metadata lookup yields a warning and cannot abort acquisition export. Trust
is scoped to the exact repository for that Git invocation, not a global change.
No critical firmware/controller defect was discovered and no station firmware
correction or rebuild was needed. Compilation results from the earlier stage
remain earlier evidence, not new build claims.

## Integration configuration

- B custom TCP, port 5001, persistent four-byte big-endian length-prefixed JSON.
- B alone calculates verdicts. Gateway sends runtime CONFIGURE and preserves
  immutable IDs, frozen configuration, boot/batch/run fences and bounded QUERY.
- Gateway: pinned requirements in root requirements.txt, Python 3.11.
- Native B tests: installed Visual Studio 2022 Build Tools vcvars64 at
  `C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat`;
  override with B_VCVARS64. Include Windows SDK, cl, ws2_32 and bcrypt libraries.
- A/operator native launcher still hard-codes the absent Community-edition
  vcvars path and relative compile.cmd; coordinate its correction with its
  owner before claiming the complete operator/native integration suite passed.
- Broker is unnecessary for B TCP, but required for operator MQTT. Recreate the
  private production listener, password file and documented ACL roles on the
  integration host. Keep the gateway_operator/operator environment variables
  private. Use the separate benchmark endpoint/1884 agreed with A's owner.
- Recreate host-specific Wi-Fi/COM/IP settings and evidence paths. Historical
  B COM3, B .3 and gateway .11 addresses are not portable configuration.

The [joint checklist](inspection-integration-checklist.md) gives the validated
launcher flags, configuration sequence, acceptance gates and evidence per test.
The integrated launcher needs --benchmark-output to enable operator mode
switching; a production-only command does not exercise those transitions.

## Evidence package and sharing

Local delivery root in this Codex workspace:
`outputs/inspection-integration/`. Shareable archive:
`outputs/inspection-integration/package-02/inspection-evidence-share.zip`.
Its sibling `.sha256` and internal SHA256-MANIFEST.csv identify exact bytes.
The source evidence remains unchanged in the user's OneDrive project's
`inspection-output`. A separate private backup is created under this Codex
workspace's `work/inspection-private-backup-02`; it includes original PCAPNGs
and logs and is **not** part of the share ZIP. It is not encrypted; retain it
on access-controlled local storage and transfer only the share package.
The earlier package/backup-01 is preserved as a packaging checkpoint; package-02
also includes the saved final gateway test log and station-test summary.

The package includes timed/configuration reports, per-job/per-run CSV, normal
and fault comparisons, latency/recovery plots, overhead, resource minima,
firmware/source provenance, redacted textual log copies, original-hash packet
references, all physical resilience attempts and this checklist/report.
Checksums establish integrity, not independent experimental validation.

The desktop screenshot runtime failed with "failed to write kernel assets:
The system cannot find the path specified" even after reset/retry. Supplied
annotated TShark extracts are real decoded packet evidence, clearly labelled
as **not GUI screenshots**. The selected TCP/MQTT part-4 extracts show matching
IDs and stages; Modbus annotation identifies the matched FC16 transaction and
explains why it is not completion. If the submission demands GUI screenshots,
capture them later from the same original frame references. This remains a
submission presentation gap, not a reason to repeat the experiments.

## Remaining work and recommended sequence

1. Other member completes ATR measurement audit and supplies A's actual image,
   COM/IP, mode and their operator/benchmark regression status.
2. Jointly agree branch integration and fix the A/operator test launcher in its
   ownership area; no merge or such repair was performed in this follow-up.
3. Recreate private configuration and verify ready A/B/lease, then J01/J02
   block-policy batches and J03 fault policy. Confirm original IDs and four
   PASS/two FAIL for each unchanged-rule six-part batch.
4. Run runtime settings, Pause/Resume/Stop, duplicates/stale fixtures, operator
   loss, explicit reboot recovery and mode transitions. Preserve all outcomes.
5. Complete isolated B Wi-Fi-loss tests on a suitable AP when available; record
   BLOCKED until then. The Modbus long-stall fixture remains a baseline limit.
6. Collect joint logs/captures/reports, add GUI screenshots if required, and
   assemble final diagrams, protocol rationale, contribution table and demo.

No complete-system physical success is claimed. No bonus sleep/encryption/OTA
work was started. Check any separate instructor policy on AI disclosure.
