# Wireshark GUI screenshots: remaining presentation item

Status: NOT CAPTURED. Both supported desktop interfaces failed to initialize
with `failed to write kernel assets: The system cannot find the path specified
(os error 3)`. Existing annotated TShark PNGs are packet extracts, not GUI
screenshots. No successful experiment needs to be repeated for this item.

Use unchanged originals from the private backup/source evidence. Verify their
SHA-256 against `annotated-packets/packet-extracts.json` in the share package
before taking screenshots. The original PCAPNG must remain private; a display
filter is not credential redaction of the saved capture.

| View | Original capture and frame | GUI action and annotation |
|---|---|---|
| TCP request | tcp-normal-01/capture.pcapng, frame 23 | Filter tcp.port == 5001, Go to packet 23. Expand TCP payload/JSON, show job ending 000004 and part 4. Caption: identified INSPECT request. |
| TCP receipt and acceptance | Same capture, frames 24 and 26 | Show original matching job/boot/batch/run. Caption: separate RECEIVED and ACCEPTED, not a TCP ACK. |
| TCP result | Same capture, frame 28 | Show COMPLETED and B verdict FAIL, elapsed 100 ms, N=3 K=-1; note the heartbeat coalesced in the same TCP segment. |
| MQTT request two hops | mqtt-normal-01/capture.pcapng, frames 29 and 38 | Filter tcp.port == 1883 && mqtt.msgtype == 3. Expand the inspection request topic and runtime CONFIGURE payload. Show the broker local and Wi-Fi legs as distinct transmissions, not duplicate execution. |
| MQTT application responses | Same capture, frame 43 and verified part-4 frames from packet-extracts.json | Show ack/result topics and original IDs; do not call PUBACK completion. No CONNECT, password, unrelated stream or credential bytes may be visible. |
| Modbus handshake | modbus-normal-01/capture.pcapng, frames 10 and 11 | Decode As Modbus/TCP on port 5502. Show transaction 4 and function 16 request/response; caption explicitly says write success is not the inspection verdict. Add later response-read/application result evidence from the existing events/jobs report. |

For each view: keep the relevant packet list and decoded fields legible, save
the actual application screenshot, and add the caption/frame reference in the
report. Do not alter original capture timestamps, IDs or measurements. Before
sharing, review the selected screenshot itself for credentials. Never export
an entire Follow TCP Stream for MQTT without credential redaction. A screenshot
crop cannot make the original raw capture safe to publish.

Record source capture hash, frame numbers, display/decode filter, screenshot
filename, reviewer, capture date and redactions. Once the desktop runtime is
available or a team member captures these views manually, replace the NOT
CAPTURED status, add the verified image files, and regenerate the final package
and checksum. Do not mark this item complete solely because the guide exists.
