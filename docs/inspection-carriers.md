# Inspection transport contracts

The existing B client and controller own operation recovery. ESP32 B selects one carrier in menuconfig. The shared station protocol owns runtime configuration, receipt, acceptance, completion, verdicts and duplicate protection.

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Configured: CONFIGURE valid; RECEIVED, ACCEPTED, COMPLETED
    Idle --> Idle: CONFIGURE invalid; RECEIVED, REJECTED
    Configured --> Busy: INSPECT valid; RECEIVED, ACCEPTED
    Busy --> Busy: Same job ID; cached IN_PROGRESS, no new timer
    Busy --> Configured: B timer finishes; cached COMPLETED verdict
    Configured --> Configured: Same completed ID; replay cached result
    Configured --> Idle: CLOSE after work settles
    Busy --> Busy: Link lost; timer and history remain in RAM
```

Gateway delivery evidence, B application acceptance and B completion are
distinct. Recovery resends the immutable original ID or queries it; reconnect
does not create a new job. A B reboot changes the boot ID and loses RAM history,
so old work remains uncertain until explicit reconciliation. See the
[physical comparison runbook](inspection-experiment.md) for pilot and evidence
instructions.

- Custom TCP on 5001 preserves the four-byte big-endian JSON length prefix.
- MQTT QoS 1 uses non-retained JSON under mct431/inspection/v1/b/. The gateway publishes request and subscribes to ack, result and status. Receipt and acceptance use ack, completion and rejection use result, and heartbeat and progress use status. Broker acknowledgements are separate from application results. Configure distinct B and gateway credentials. ESP32 B uses plain TCP on the isolated network. The gateway supports a CA-verified TLS listener.
- Modbus TCP on 5502 uses unit 1. FC16 writes and FC03 reads carry complete inspection JSON messages as big-endian register bytes. A final odd byte is zero padded.

| Zero-based registers | Purpose |
| --- | --- |
| 0–2 | Stage an increasing 32-bit attempt token and JSON byte length. |
| 16–527 | Write sequential chunks of up to 224 bytes. |
| 600–601 | Commit the full request using the same token. |
| 640–642 | Peek at the oldest response token and byte length, or read zeros. |
| 656–1167 | Read the pinned JSON response in bounded chunks. |
| 1200–1201 | Consume the response with its token. |

An incomplete or non-contiguous stage cannot commit. The connection serializes mailbox traffic and its tokens reset on reconnect. B retains the same boot-scoped application history. The gateway uses immutable operation IDs and QUERY recovery after lost responses. Polling and register transactions contribute to the measured application latency.
