# Milestone 2 host-only benchmark engine

## Running a software experiment

From the repository root, use Python 3.11 or later and choose a new output directory.

```text
python -B -m gateway.benchmark --software --profile udp --condition controlled-fault --messages 8 --rate 10 --output benchmark-output/mock-001
python -B -m unittest discover -s gateway/benchmark/tests -p "test_*.py"
```

The profile label selects a matrix condition. In software mode, the mock controlled script omits one reply, corrupts one after CRC, duplicates one, and reports a simulated interruption and reconnection per eight sequences. Real-clock mock results can vary with system load. The tests use virtual time for repeatable timing assertions. Native ATR conformance needs a host C compiler. Set `CC` to choose a compiler if the default `gcc` on Windows or `cc` elsewhere is unavailable. Use `CC=cl` from a configured Visual Studio developer shell for MSVC. The [Batch 3 guide](benchmark-transports.md) covers physical pilots and adapter timing boundaries.

`config.test_matrix()` enumerates 216 runs across six protocol profiles, three sizes, two rates, three repetitions and two conditions. Each matrix run has 500 messages and a unique nonzero test ID. Short runs require explicit software labelling.

## Data flow and adapter contract

1. `runner.run_benchmark` connects the adapter, starts the gateway clock and creates one request per planned sequence. After generating the deterministic ATR, it passes the bytes and a send-handoff callback to the adapter.
2. The adapter calls the callback once during `send` at its documented I/O handoff. The callback must run before a reply becomes available to the receiver. Physical adapters pass an explicit timestamp from the runner's clock. Application enqueue time and hardware wire time are separate boundaries. A failed I/O operation reports `OSError`; a send can report failure after a known handoff.
3. The independent reader receives complete ATR bytes or optional link notices. `ResponseTracker.response` validates length, CRC and deterministic payload before trusting response identifiers. The tracker associates each response with `(test_id, seq)` and records the first matching valid response and all observed response events.
4. `metrics.summarize` derives aggregate values. `export.export_run` writes three CSVs and a manifest to a new directory. The manifest is written last and identifies the schema version, adapter, configuration, effective window and recovery intervals. Missing numeric values are blank in CSV and null in JSON.

Connection, send and close must be bounded by the adapter. `send` returns after the handoff path. Waiting for a peer application result belongs to `receive`. Transport drivers must enforce their own transaction capacity when work can remain active beyond the runner deadline. For example, a serialized Modbus adapter may advertise a limit of one, keep write and response-read transactions in the same sample, and prevent a stale register result from ending a sample. For MQTT, broker acknowledgement can be transport evidence. Only a correlated ATR returned by the receiving application can end a sample.

## Measurement definitions

| Measurement | Definition |
| --- | --- |
| Schedule and handoff | Sequence `n` has an absolute target of run start plus `n / rate` seconds. The runner skips expired slots and slots less than half an interval from the previous attempt or handoff. It also skips slots at the configured or adapter outstanding limit, whichever is smaller. A logical outstanding slot is released on the first valid response or expiry of the deadline. Scheduling delay is the actual handoff minus the target, in milliseconds. |
| Observation interval | Starts after connection and ends after the send loop finishes, plus one response deadline and the configured post-send window. The end is exclusive. Evidence outside the interval is excluded from response statistics. Cleanup errors can still appear as events. A connection failure has zero observation duration and every scheduled request is unsent. |
| RTT and delivery | RTT is gateway receive observation minus handoff, in milliseconds. Statistics include the first valid response for each sent request, even if late. A matching valid response at or before its deadline succeeds if observed within the run interval. Delivery success percent divides on-time responses by all scheduled requests, including unsent ones. |
| RTT summaries | P95 uses nearest rank, at `ceil(0.95 × samples)` in ascending order. Standard deviation is population SD. Jitter is the mean absolute difference between consecutive valid RTT samples in sequence order, skipping gaps. An empty sample has no RTT statistics. A single sample has zero SD and undefined jitter. |
| Goodput and send rate | Goodput is unique correct payload bytes observed in the interval divided by the interval in seconds. This includes late first responses. The achieved sending rate uses `(handoffs - 1) / (last handoff - first handoff)`. An absent or zero send span has no achieved rate. A zero-duration run has no goodput value. |
| Error counts | Missing means a request was sent but had no valid response when observation ended. Unsent and late outcomes still fail the deadline. Duplicate, late and out-of-order event counts are available separately. A first valid response is out of order when its sequence is below the highest already validated for that run. Corruption is counted without assigning the event to an untrusted ID. |
| Recovery | Starts at a reported interruption and ends at the first unique valid response observed after reported reconnection. Repeated interruption notices before reconnection preserve the original start. Pending intervals have no duration. A run without an interruption has no recovery time. |

## Output files

All exported CSV clock values ending in `_s` are seconds relative to gateway run start. Fields ending in `_ms` are durations in milliseconds. `requests.csv` has one row per planned sequence with target, handoff, first valid receive, deadline outcome and unsent reason. `events.csv` stores observed records and link or transport events, with raw ATR hex where applicable. `summary.csv` holds one row for the run. Output directories are separate from the production SQLite ledger and serial capture.

The existing Milestone 1 native station regressions still require the Windows MSVC setup expected by their harnesses. The missing `vcvars64.bat` on the current machine blocks those suites during setup. The software benchmark does not alter the regression harnesses or produce physical evidence.
