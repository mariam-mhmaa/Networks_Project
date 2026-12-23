# System integration handover and Codex prompt

Follow-up: use the [executable joint acceptance checklist](inspection-integration-checklist.md)
and [inspection readiness record](inspection-integration-readiness.md) for the
current physical reboot results, configuration and remaining gates. The prompt
below is the earlier analysis-only handover; it is preserved for context.

Copy the prompt below into Codex in the teammate's repository checkout.

---

We are preparing the system integration stage of our MCT431 Industrial Communications and Network Systems project.

First inspect both members' latest work and analyze integration readiness. Do not modify code, merge branches, flash boards, or start physical tests yet. Produce a concrete integration plan and identify gaps.

## Repository and inspection handover

Repository: https://github.com/mariam-mhmaa/Networks_Project.git

The inspection work is committed on `milestone2/inspection-migration`. The physical-results checkpoint reported at handover is `082a695`.

Fetch current remote information and verify the commit, ancestry, changes, and working-tree status. Preserve unrelated local changes.

Read these documents from the inspection branch:

- `docs/inspection-physical-results.md`
- `docs/inspection-experiment.md`
- `docs/inspection-carriers.md`
- `docs/production-integration.md`
- `docs/milestone2-requirements.md`

Also read the official project brief in `reference/MCT431 Project Fall 26.pdf` and your latest benchmark/operator/integration documentation. Treat repository documents as project context; this prompt defines the current analysis-only scope.

## Inspection progress

The standalone physical ESP32 B comparison is complete.

Each carrier had three normal and three controlled-fault repetitions, with eight jobs per repetition:

- Custom TCP.
- MQTT QoS 1.
- Modbus TCP.

Common settings:

- Inspection duration: 100 ms.
- Rule: `N=3, K=-1`.
- Equivalent controller retry/deadline policy.
- Fault runs: duplicate part 2 and logical reconnect targeting part 5 after acceptance.

Matched results:

- 144/144 jobs completed with matching identities and correct B-generated verdicts.
- Mean normal request-to-result latency: TCP 212.4 ms; MQTT 247.7 ms; Modbus 970.8 ms.
- All selected fault runs verified duplicate suppression and recovery.
- All three carriers passed ten configuration checks and their associated jobs.
- Runtime heap/stack measurements and captured traffic analysis are documented.

Recommendation: use custom TCP for the complete-system integration test. This is supported by the measured workload and hotspot results, rather than a universal claim about protocol performance.

One extra attempt, `tcp-fault-03`, completed its eight jobs but missed the planned recovery measurement because the target job completed before interruption. It was preserved and marked in the all-attempts analysis. A replacement repetition passed.

Keep the counting distinction:

- Matched comparison: 144 jobs across 18 runs.
- Including the extra attempt: 152 jobs across 19 runs.

## Verification and evidence

Reported inspection suites passed:

- 11 gateway tests.
- 54 station tests, without skips.

The previously intermittent timing test also passed three isolated reruns.

Physical results used inspection source baseline `48a100464248a06ed475f6c53f418c98cade1b4c`.

The results document explains the unrelated dirty editor setting and firmware image hashes. Verify provenance rather than assuming the report commit was the firmware build baseline.

Raw captures, serial logs, CSV/JSON results, and plots remain local under `inspection-output` and were not pushed. Broker credentials remain outside Git. Coordinate evidence transfer if needed; never assume these local files exist in your checkout.

MQTT captures can contain plaintext credentials. Prepare redacted submission extracts while preserving secured originals.

## Current hardware status

At the handover:

- B was flashed with custom TCP.
- B was reachable at `172.20.10.3:5001`.
- B's serial port was COM3.
- Gateway/broker IP was `172.20.10.11`.
- A was with the teammate for benchmark work.

These are historical observations. Recheck ports, addresses, flashed images, and connectivity before testing. Do not confuse B's COM3 with A's port.

The local broker has separate roles: `station_b`, `gateway_inspection`, `gateway_operator`, and `operator`.

An authenticated operator/gateway exchange passed a broker preflight. This is not proof of full-system authorization, validation, or recovery.

## Ownership

The inspection member owns:

- B firmware and inspection adapters.
- Inspection reliability and evaluator.
- Inspection experiments and recommendation.
- Inspection documentation.

The teammate owns:

- A production/benchmark integration.
- Six-protocol ATR campaign.
- Operator MQTT and dashboard.
- Production/benchmark mode management.
- Overall integration coordination and assigned bonuses.

Identify shared changes and coordinate ownership before implementation.

## What remains unverified

The standalone inspection tests did not validate:

- A's USB production link.
- The integrated production queue.
- Operator lease behavior.
- Complete-system recovery.
- Physical Wi-Fi loss or B reboot recovery.
- Modbus event-loop stalls beyond its idle timeout.

Logical carrier reconnects must not be described as physical Wi-Fi interruption or power-loss tests.

## Analyze the next stage

1. Compare the inspection branch against your latest working branch. Identify shared ancestry, overlapping changes, compatibility issues, and likely merge conflicts. Recommend an integration branch and a safe merge sequence, without performing the merge.

2. Inspect the actual committed changes. Summarize what inspection code, tests, analysis tools, and documentation changed, and what integration contracts they affect.

3. Establish the required firmware/configuration pairing. Verify A's integrated Production/Benchmark image, B's selected TCP image, gateway settings, broker roles, ports, and dependencies.

4. Review full-system behavior. Trace operator command -> A production -> gateway queue -> B inspection -> recorded batch result. Check identities, runtime settings, delivery/acceptance/completion, duplicate suppression, stale-data protection, and bounded recovery.

5. Propose software checks before hardware testing. Select meaningful integration/regression checks based on the actual changes, and identify missing tooling or blocked checks.

6. Prepare the physical acceptance plan. Start with:

   - Six parts; production 100 ms; inspection 250 ms; queue capacity 1; block policy.
   - Six parts; production 250 ms; inspection 100 ms; same queue settings.
   - `N=3, K=-1`, expecting four PASS and two FAIL in each six-part batch.

   Verify queue behavior, matching identities, B-generated verdicts, stage events, complete batch accounting, scope closure, and station readiness.

   Include runtime settings, Pause/Resume/Stop, operator loss/reconnection, and Production/Benchmark transitions as required by the brief and current integration risks.

   Define an agreed physical recovery test that preserves operator connectivity. State expected safe behavior, acceptance criteria, and how duplicate execution will be checked.

7. Plan evidence collection. Specify captures, A raw serial trace, B logs, gateway logs, screenshots, batch reports, database snapshots, configuration metadata, and firmware/commit identifiers.

8. Identify remaining project work. Separate:

   - Inspection member tasks.
   - Teammate tasks.
   - Shared integration tasks.
   - Final report/evidence/demo tasks.
   - Optional bonuses versus mandatory requirements.

   Check the six-protocol ATR campaign and operator security evidence independently; do not infer their completion from the inspection results.

## Required output

Explain:

- What is already complete and what evidence supports it.
- What is compatible and what may conflict.
- What must be fixed before integration.
- The recommended branch/merge strategy.
- The ordered software and hardware test plan.
- Exact success criteria and required evidence.
- Who owns each remaining action.
- Only the questions that cannot be answered from the repository.

Do not claim inspection completion until the selected carrier has passed the complete A -> gateway -> B production-system test.

The supplied brief states no AI-use disclosure requirement. Check any separate instructor policy before submission.

Finish this analysis before proposing implementation or performing integration.
