# Controlled benchmark faults

Select a controlled condition and an explicit named plan, or use the standard plan generated from the run length. A plan is JSON with `name`, optional zero-based sequence lists `omit`, `corrupt`, `duplicate`, and `interrupt`, and optional `outage_s`. Targets outside the scheduled run are rejected.

| Fault | Injection point | Behavior |
| --- | --- | --- |
| Omit | Gateway request path before send | Leaves the scheduled slot unsent and counts it in the delivery denominator. |
| Corrupt | Gateway request path after CRC | Flips one payload bit and retains the original CRC. Logs actual execution only after transport handoff. |
| Duplicate | Gateway response path before accounting | Clones the first validated response once. This exercises duplicate accounting across all profiles, including serialized Modbus. It does not create a second packet on the wire. |
| Wire duplicate | Selected request carrier | Set `wire_duplicate` to a list of sequence numbers. Sends the same ATR a second time after the original handoff and records that second handoff. Replies remain correlated to the original request. Capture both sends separately from application response duplication. |
| Interrupt | Gateway adapter | Cancels the old reader, closes the adapter, waits for the specified duration and reconnects once under the adapter’s timeout. Keeps the original test ID and absolute send schedule. Earlier sequences cannot end recovery. |

`events.csv` records the fault name, injection location, sequence, timestamp and whether it occurred. A target can remain unexecuted when the send slot expires or when no valid response is available to clone. Recovery runs from the completed logical close to the first valid reply for a later sequence after readiness. This operation does not unplug a cable or power-cycle the device. Record any separately observed physical link interruption or reboot as such. An absent recovery sample remains blank.

On Python 3.11, the MQTT receiver keeps read deadlines in the receiver task so a publication arriving during cancellation cannot keep the old reader alive. This allows the runner to close the adapter and perform the planned reconnect.
