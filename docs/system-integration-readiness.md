# Batch 5I system integration readiness

The merged software is ready for the joint bench preflight. Physical acceptance
requires both ESP32s, the operator client, the isolated LAN and fresh device
identification. All twelve joint cases await the physical session. J10 also
requires the ability to disconnect B alone without resetting it or disrupting
the gateway and operator.

## Source checkpoints and merge

| Checkpoint | Commit | Commits past baseline |
| --- | --- | ---: |
| Shared Milestone 2 baseline | `376df13370d8f9c1081b8936aeb52d77695a2b39` | 0 |
| `milestone2/physical-validation` | `091d082ade24e02c4058da4b2f9ed22e05bd976a` | 5 |
| `milestone2/inspection-migration` | `5e17b6f6956e284cfefac1b3838cf3bc4f32efbb` | 9 |
| Two-parent merge on `milestone2/system-integration` | `290364cd0b3c921517254214f50950135d04652c` | |

The two overlapping inspection fixtures, `test_application.py` and
`test_tcp_transport.py`, use the Batch 5S shared MSVC helper with
`B_VCVARS64` and the inspection branch's compiler deadlines of 240 s and
180 s, respectively. All evaluator configuration checks were retained. The
native mailbox test uses the same Windows compiler helper with a 180 s
deadline and retains its explicit `CC` path. The merge preserves the MQTT
shutdown race fixes and the benchmark MQTT and Modbus corrections from
physical-validation. It brings in inspection preparation, packaging,
resilience checks and standalone evidence from inspection-migration.

The configuration uses A over exclusive USB serial, B over production custom
TCP on 5001, authenticated operator MQTT on 1883, a distinct benchmark broker
on 1884, and operator HTTP/WebSocket on 8080. The joint kit creates a new
attempt with its own gateway ledger, serial trace and benchmark outputs.
The restart tests reuse the corresponding ledger within an attempt.

## Combined software checks

Run these commands from the integration checkout with the pinned requirements
installed in Python 3.11, x64 MSVC Build Tools and the Windows SDK available,
and Node on PATH. The local run reused the Batch 5S virtual environment.
`python -m pip check` reported no broken requirements.

| Command | Passed | Wall time |
| --- | ---: | ---: |
| `python -B -m unittest discover -s gateway/operator/tests -p 'test_*.py' -v` | 38 | 74.214 s |
| `python -B -m unittest discover -s stations/production/tests -p 'test_*.py' -v` | 72 | 61.904 s |
| `python -B -m unittest discover -s stations/inspection/tests -p 'test_*.py' -v` | 54 | 38.232 s |
| `python -B -m unittest discover -s gateway/inspection/tests -p 'test_*.py' -v` | 24 | 13.513 s |
| `python -B -m unittest discover -s gateway/benchmark/tests -p 'test_*.py' -v` | 50 | 8.880 s |
| `python -B -m unittest discover -s operator_ui -p 'test_gateway.py' -v` | 7 | 3.403 s |
| `node --test operator_ui/test_client.mjs` | 1 file, nine checks | 0.485 s |

The Python test definition inventory was compared with both parents and
matched every merged test name to a regression log. All seven commands exited
zero with zero skips. The suites cover station command and inspection
contracts, queue policy, runtime settings, mode and readiness gates, MQTT
shutdown, protocol carriers, WebSocket, recovery, and evidence tools.

Two isolated loopback instances of Mosquitto 2.1.4 passed 11 authentication,
ACL and broker-separation checks in 8.479 s. The production broker logged the
expected denials. The real gateway and both native C stations passed two
six-part runs through authenticated operator MQTT. Each produced and inspected
six distinct parts with four PASS and two FAIL, stayed within the queue and
reservation limit of one, and returned to ready Idle with both scopes closed.
The same smoke run verified duplicate Start, automatic pause after operator
disconnect, reconnect remaining paused, and terminal Stop and scope closure.
The native smoke took 24.921 s. A final rerun of the four preparation tests
passed in 0.120 s. The logs and results are software evidence.

## Firmware compatibility

The A integrated firmware, its production implementation and the embedded
shared sources match the A validation baseline. B's inspection firmware and
shared station sources match its physical comparison source
`48a100464248a06ed475f6c53f418c98cade1b4c`. The selected B carrier is custom
TCP on port 5001 with diagnostic echo disabled and resource logging enabled.

Both firmware projects built at merge commit
`290364cd0b3c921517254214f50950135d04652c` with ESP-IDF v6.1.1 and target
`esp32`. The builds used local placeholder network settings. The installed
Xtensa tools were selected for this process after the general exporter
reported missing tools for its full tool set. Each build emitted five IDF
CMake warnings about private Wi-Fi include paths and six Bluetooth Kconfig
warning lines. Neither build reported a project C compiler warning.

| Project | Configured flash | Application bytes | Application SHA-256 |
| --- | --- | ---: | --- |
| A, `stations/benchmark/firmware` | 4 MB | 804,560 | `fa4ba8d3493e43f9fb0e8b9456079f9d2fb9d8a1d67dbcb7d9183eac17ccec5a` |
| B, `stations/inspection` | 2 MB | 811,840 | `ccc8db8a09d2dbad9e746f9c3c7ac6ed8376cb334c127b8e5a238520c3b24b45` |

Both use the partition table at `0x8000`, with 24 KiB NVS at `0x9000`,
4 KiB PHY data at `0xf000`, and a 1 MiB factory application at `0x10000`.
The partition table SHA-256 for both is
`7f00b6c042a89b15b0cac534f82ed988caf29278ff5700b0c511eb1b5bb7c820`.
Exact `idf.py` invocations, defaults, decoded tables, warning logs and hashes
are in `firmware-A/`, `firmware-B/` and `firmware-summary.json` under the
local Batch 5I evidence directory.

No code change requires a reflash. At preflight, confirm A's production boot
and B's selected carrier, along with the image provenance listed in the kit.
Reuse the validated images if their compiled Wi-Fi and MQTT settings fit the
joint LAN. A's Wi-Fi and MQTT settings apply to its benchmark mode, while B
requires Wi-Fi for production. A reprovisioning decision is conditional on
actual endpoint and firmware compatibility during that session. Both boards
remained untouched during Batch 5I.

## Joint preflight and evidence

Follow [the exact launch commands and endpoint discovery](system-integration-preflight.md)
and [the ordered J01–J12 checklist](inspection-integration-checklist.md). Both
board owners need the labelled USB data cables, stable power, gateway PC,
operator browser or PC, isolated WPA2 LAN, private broker configuration and
tools for serial logging and Wireshark capture. Rediscover IP and COM values at
the bench. Keep MQTT CONNECT captures private and use redacted extracts for
sharing. Plan J09 resets and J10 isolated disconnections with both owners.

Local Batch 5I evidence is under `build/batch5i-evidence/`. It includes the
per-suite logs and commands, the test inventory, the `native-attempt-01/`
broker and gateway records, and the unexecuted `joint-ready-template/` kit.
The complete A dataset and its accepted 216 cells and 108,000 scheduled
requests are preserved. The accepted ZIP SHA-256 is
`5de900a018ca062660cc542086d69f3d0a931ff830d9dfb8dec5666c6d1b5e19`.
Batch 5S evidence remains separate. The committed sanitized inspection archive
has 333 entries, all readable, with SHA-256
`c1f967f30ed4b7989970f8c1613790b90dea3d17bb06e305525331ec842e2076`.
The inspection baseline remains 144 jobs in 18 accepted runs and 152 jobs
over all 19 attempts. The two later accepted standalone B reboot cases
remain in the inspection evidence.
