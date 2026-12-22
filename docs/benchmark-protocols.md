# Benchmark MQTT topic contract

MQTT uses the 3.1.1 request/response subset on an isolated broker. The gateway opens a clean session, subscribes, and confirms that A replies to a probe before scheduling. Each connection, including a controlled reconnect, gets a new random topic token. The ATR test ID stays unchanged during a same-run reconnect.

Base topic `mct431/bench/v1/<device>/q<0|1>/<24-hex-session>`.

| Leaf | Publisher | Payload and QoS |
| --- | --- | --- |
| `request` | Gateway | Raw ATR at the profile's QoS. |
| `response` | A | Exact valid ATR at the same QoS. |
| `probe` | Gateway | `ready` at QoS 0. |
| `diagnostic` | A | ASCII readiness or rejection with boot identifier and counters at QoS 0. |

All published messages are non-retained. The receiver acknowledges QoS 1 packets at the MQTT layer and forwards valid application duplicates to the tracker. PUBACK never ends an RTT sample. The clean session does not replay in-flight publications on reconnect. The implemented client subset has bounded packets and an ACK window and supports plain TCP for the isolated lab network.

## Modbus TCP register contract

Default TCP port 1502, unit ID 1, zero-based register offsets. Each register contains two bytes in big-endian order. The ATR bytes are copied unchanged, with zero padding after the declared length. The gateway writes a complete staging block with FC 16 and then commits with a second FC 16 using a strictly increasing nonzero 32-bit token on that connection. Short writes invalidate staging. A commit consumes staging and an old token cannot publish again.

| Registers | Access | Contents |
| --- | --- | --- |
| 0–69 | Write as a complete block | ATR byte length and 69 words of request ATR. |
| 80–81 | Write as a complete block | Publication token, high word first. |
| 96–170 | Read as a complete block | Status, token (two words), byte length, request sequence (two words), and 69 words of response ATR. |
| 176–183 | Read as a complete block | 32-bit valid, invalid, framing-error and TX-error counters. |

Status 0 is empty, 1 is reserved for processing, 2 is a validated completed echo, and 3 is rejection. The current responder validates during commit and publishes the final snapshot before returning from commit processing. One connection owns one staging and response snapshot. A subsequent commit cannot overwrite a snapshot until the peer reads the complete response block. One gateway transaction is in flight and polls FC 03 until it reads the matching token and sequence. RTT starts when the staging request is handed to the socket and includes both write responses, validation and subsequent reads. Successful writes never satisfy delivery. Serial transactions may miss requested send slots, especially at 50 messages/s.

After reading the final snapshot, the gateway gives its waiting receiver a turn before it checks the next send slot. The receiver uses the timestamp taken when the snapshot was decoded.

Protocol references. [MQTT 3.1.1](https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html) and [Modbus Application Protocol](https://www.modbus.org/docs/Modbus_Application_Protocol_V1_1b3.pdf).
