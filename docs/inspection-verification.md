# Inspection migration verification record

This is the earlier software-stage record. Later physical and configuration
checks are in [inspection-physical-results.md](inspection-physical-results.md).
The latest regression totals, physical reboot follow-up and integration gates
are in [inspection-integration-readiness.md](inspection-integration-readiness.md).
Earlier pending statements below describe the date/stage at which they were written.

Date: 2026-12-22. Starting commit:
`376df13370d8f9c1081b8936aeb52d77695a2b39` on
`origin/milestone2/production-integration`. Work branch:
`milestone2/inspection-migration`. This record describes checks reproduced
after branching; older checkpoint reports remain reported evidence.

## Reproduced software checks

Run from the repository root with the pinned Python 3.11 `.venv`:

| Check | Result | Scope |
|---|---|---|
| `python -B -m unittest discover -s gateway/inspection/tests -p "test_*.py"` | 9 passed | Gateway fixtures, native C Modbus mailbox contract, and mixed analysis export. |
| `python -B -m unittest discover -s stations/inspection/tests -p "test_*.py"` | 54 passed | Scripted controller, native C B application and native TCP loopback transport. |
| `test_mqtt_integration.py`, `test_mode.py`, `test_history.py`, `test_evidence.py` under `gateway/operator/tests` | 15 passed | Related operator/broker fixtures and integration state checks. |

The broader operator suite's `test_operator.py` imports A's native integrated
fixture, whose launcher still points to an absent Visual Studio Community
path. It is in the A/integration ownership area and was not changed here.
The four focused related suites above passed; the full operator suite is not
claimed as passing. Native B fixtures now use the installed Visual Studio
2022 Build Tools and an absolute batch-script path. The scripted timing tests
use enough host scheduling slack to test bounded retries without spuriously
exhausting the separate absolute cap under Windows load.

## Firmware builds

ESP-IDF v6.1 target `esp32`; application partition 1,048,576 bytes.
Builds below used local, non-secret, compile-only Wi-Fi placeholders so that
the full carrier and diagnostic paths were linked. The builds were not flashed.
The ignored local TCP configuration also built, but its resource log option
was off and it is excluded from this like-for-like table.

| B carrier | App `.bin` bytes | Linked DRAM bytes | Linked DRAM free bytes | Linked IRAM bytes |
|---|---:|---:|---:|---:|
| Custom TCP | 805,536 | 148,655 | 32,081 | 87,451 |
| MQTT QoS 1 | 806,800 | 154,367 | 26,369 | 87,451 |
| Modbus TCP | 806,272 | 157,975 | 22,761 | 87,451 |

ESP-IDF emitted its own Kconfig bool-default notes and CMake object-path
warnings because the repository resides under a long OneDrive path. All
reported firmware images linked and passed partition-size checks. Linked DRAM
is **not** runtime free heap. Enable the same resource-log option and capture
`heap_free`, `heap_min`, `heap_largest` and inspection-task stack low-water
values during each physical pilot.

## Findings and remaining proof

The existing implementation retains B verdict computation, immutable
job/command IDs, distinct RECEIVED/ACCEPTED/COMPLETED stages, bounded retries,
cached duplicate results, QUERY recovery and boot/run/batch fencing. Software
fixture checks now also cover invalid/duplicate CONFIGURE and runtime rule and
duration changes across all three carrier adapters. The mocked carrier
fixture is not evidence of real Mosquitto authorization or ESP32 timing.

The native Modbus mailbox fixture passed incomplete-stage, stale-token and
unread-response checks. A deliberately stalled ESP32 Modbus event loop and its
three-second connection timeout have **not** been exercised on hardware.
The evaluator now has a separate `--command-checks` run that records ten
configuration checks and two B jobs. The new path passed against native B C
code over loopback TCP; MQTT and Modbus hardware runs remain unverified.
Normal and command-check reports can be analyzed together without mixing
their latency samples.
Real broker interoperability, PCAPNG overhead, runtime heap/task stack margin,
logical and Wi-Fi fault recovery, and complete production-system validation
are pending. No carrier recommendation is made from these software results.

Use [inspection-experiment.md](inspection-experiment.md) for the physical
pilots, repeated normal/fault runs, captures and final integration gate.
