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
