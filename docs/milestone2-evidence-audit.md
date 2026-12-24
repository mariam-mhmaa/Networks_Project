# Milestone 2 evidence audit

Checked on 24 December 2026 against the assignment brief. "Verified" means the evidence files were opened or recalculated for this audit. "Recorded" means an earlier signed-off report describes it. Build paths are on the gateway laptop.

## Project requirements

| Requirement | Status | Evidence |
| --- | --- | --- |
| I. Both modes, selected by the operator | Verified | Both modes operated from the separate laptop. [Final report](system-integration-final-network.md) |
| II. Batches with unique part IDs | Verified | Batches 25–35: 50 parts, IDs 87–136, no repeats |
| III. B's configurable rule | Verified | All 50 verdicts recalculated from B's confirmed N and K: 0 mismatches. Request and result IDs match. |
| IV. Queue capacity and full policy | Verified for waiting; recorded for Fault | Batches 26 and 31. Fault: J03 and Batch 18 |
| V. Run-time timings, both bottlenecks | Verified | Batches 31 and 32 |
| VI. Four states and batch completion | Recorded; completion verified | J01–J05, J08, J09 |
| VII. Delivery, acceptance and completion kept separate | Verified | All 148 station operations in Batches 25–35 hold three separate events. Retries: test suites and J09 |
| VIII. No duplicate execution | Verified for commands; recorded for jobs | Repeated MQTT Start made one batch. J06: B's execution count stayed at 29 |
| IX. Disconnection and stale data | Verified for B; recorded for the operator | Batch 36 (J10), J08, J09, Batch 19 |
| X. MQTT authentication and validation | Verified | Refusals from the separate laptop, with broker and gateway logs |
| XI. Simple simulation | Verified | Timers, counters and software states only |

## Benchmarking and Milestone 2 items

| Requirement | Status | Evidence |
| --- | --- | --- |
| Test record with CRC, known payload | Verified | Test suite; campaign audit rechecked replies |
| Full test matrix | Verified | 216 of 216 runs, 72 conditions with 3 repetitions, 108,000 requests |
| All required measurements | Verified | Present in `per_run.csv`, with units in `table-units.json` |
| M2.1 Production protocol chosen from data | Verified | [Protocol choice](protocol-choice.md) |
| M2.2 MQTT added beside HTTP/WebSocket | Verified | Final report |
| M2.3 Full comparison | Verified | Results archive, checksum matched |
| M2.4 Controlled faults | Verified | Campaign fault runs, fault pilots 407 and 408, denied MQTT command |
| M2.5 Protocol for each task | Verified | [Protocol choice](protocol-choice.md), written during this audit |

## Submission items

| Item | Status | What remains |
| --- | --- | --- |
| 1. Source, configuration, harness | Ready | |
| 2. Setup and test instructions | Ready | |
| 3. Architecture and state diagrams | Ready | [Architecture](architecture.md) |
| 4. Messages, MQTT topics, Modbus map | Ready | [Station](station-protocol.md), [operator](operator-protocol.md), [benchmark](benchmark-protocols.md) |
| 5. Raw CSV results | Packaged | In the draft ZIP described below |
| 6. Annotated captures and serial logs | Ready | Five annotated captures, plus TCP, WebSocket, MQTT and serial message tables, are in the project report |
| 7. Plots and interpretation | Packaged | Seven figures in the draft ZIP; interpretation in the project report |
| 8. Protocol justification | Ready | [Protocol choice](protocol-choice.md) |
| 9. Contribution table | **Incomplete** | [Contributions](contributions.md) needs full names and each member's Milestone 2 tasks |
| 10. Live demonstration | **To do** | Examiner sets the values; every member explains the work |

A draft ZIP is at `build/final-report/MCT431_Milestone2_draft.zip` on the gateway laptop. It holds the source, raw data, plots, captures with MQTT login packets removed, and a checksum list. It must be rebuilt once the contribution table is complete.

The raw inspection comparison files (`inspection-output/`) were supplied on 24 December 2026. Mean, median, P95 and standard deviation, recovery times and traffic per job were recalculated from them and match the [inspection results](inspection-physical-results.md). All 144 verdicts also match B's rule.

## Known limits

- **J10**, taking only B off Wi-Fi without restarting it, passed for a job in progress (Batch 36). The idle case was not run. This is the team's own extra test.
- The phone hotspot appears to allow three clients, so A, B and both laptops cannot all use it. A [follow-up run](system-integration-final-network.md#follow-up-tests-on-24-december-2026) tested all six profiles with both boards online.

## Test suites run for this audit

| Suite | Result |
| --- | --- |
| Operator, benchmark, gateway inspection | 39, 50 and 24 passed |
| Production station, inspection station | 73 and 54 passed |
| UI gateway, browser | 7 passed; browser file passed |
