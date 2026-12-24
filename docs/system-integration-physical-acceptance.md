# Batch 5J joint physical acceptance

Source checkpoint `2481eb4fa8ff23b6271b9a36da6b249fd80b4f31` on
`milestone2/system-integration`. The physical session began on 2026-12-23 UTC.
The local evidence directory is `build/batch5j-physical-20261223-033317Z/`.

## Topology and device identity

One Windows laptop hosted the hotspot, the gateway, both Mosquitto listeners,
the operator interfaces and evidence collection. The observed interface was
`Local Area Connection* 10` with `192.168.137.1/24`. The existing `MCT431-LAB`
hotspot used 2.4 GHz and WPA2. Its saved A provisioning matched the live
configuration. Windows' no-connections timeout was disabled. The firewall
profiles stayed enabled throughout preflight.

| Component | Observed role and endpoint |
| --- | --- |
| ESP32 A | CP210x USB-UART on `COM3`, exclusive 115200 baud production ATR/SLIP |
| ESP32 B | CP210x USB-UART on `COM5` for power and diagnostics, real custom TCP at `192.168.137.105:5001` |
| Gateway and browser | Local browser and independent clients at `192.168.137.1:8080` over HTTP/WebSocket |
| Production broker | Authenticated and role-restricted Mosquitto 2.1.4 on `192.168.137.1:1883` |
| Benchmark broker | Separate Mosquitto 2.1.4 process on `192.168.137.1:1884` |

A answered the integrated mode query with a nonce-correlated Production reply
and reported a closed idle heartbeat on boot `b6ca351f56950579fe5c27e7b32a779f`.
Its prior hardware probe identified an ESP32-D0WD-V3 rev 3.1 and 4 MiB flash.
The recorded physically validated A application SHA-256 is
`d70719de7bdae56809d7211612eb96aa9cfc1ac9668c2b56086fde13d5a067ea`.
No A flash write occurred in Batch 5J.

## ESP32 B provisioning

B ran the inspection application on COM5 but repeatedly failed association.
Its ROM probe identified an ESP32-D0WD-V3 rev 3.1 with 4 MiB physical flash.
The original bootloader selected 2 MiB. Longer read-back transfers stopped;
the preserved read-back spans `0x0` through `0xdffff` and contains the
bootloader, partition table, NVS, PHY data and all 805,536 bytes of the
original application. The extracted original application matched the prior
physical comparison SHA-256
`4a51c580077b3a424165769fa146cebcd014f38bb1ff4b4bf623776b1f8adfea`.
Both interrupted read logs and successful read-back segments are retained.

B was rebuilt with ESP-IDF v6.1.1, target `esp32`, the live hotspot settings,
custom TCP port 5001, resource logging enabled and diagnostic echo disabled.
The new partition table matched the board bytes, with the 1 MiB factory
application at `0x10000`. The verified 811,840-byte application SHA-256 is
`48198348645bbe5ee812bdfde9686eb93ec37df1ee5aa837de1861fff6aac2db`.
Only the application region `0x10000` through `0xd6fff` was written. The
write-time verification and separate `verify-flash` both succeeded. This
retained the bootloader, partition table and NVS. The serial log identified
`esp32_b_inspection`, application version `2481eb4`, and DHCP address
`192.168.137.105`. The production adapter then received a valid fresh closed
Idle heartbeat from B on boot `5eb2de295ffb5ba5c03b07c56966228b`.

## Scope of the acceptance

Independent operator sessions were co-located with the gateway. Separate-PC
operator connectivity and loss of the operator's physical LAN connection
remain follow-ups. When a second laptop is available, verify browser HTTP/WS
and authenticated MQTT from that device, then repeat the lease-loss behavior
while disconnecting only that device from the LAN. Keep the successful
co-located cases as their original evidence. J10 requires an access point
that can disconnect B alone and prevent immediate reassociation without a
board reboot or loss of the gateway and operator.

## Joint acceptance matrix

| Case | Status | Physical result and scope |
| --- | --- | --- |
| J01 | PASS | 100 ms production and 250 ms inspection. Six distinct parts, four PASS and two FAIL. Seven samples showed production waiting for capacity. Queue and reservations stayed within one. Fresh Idle was verified on the original batch after the runner initially asserted on its earlier snapshot. |
| J02 | PASS | 250 ms production and 100 ms inspection. Six distinct parts, four PASS and two FAIL. Queue was empty in 47 of 52 samples and reached one briefly. Both scopes closed. |
| J03 | PASS | Capacity-one fault policy raised `inspection queue reservation capacity exhausted` and stopped further dispatch. Closed incomplete with one produced, zero inspected, and seven unstarted. |
| J04 | PASS | The replacement batch inspected eight parts, four PASS and four FAIL. A changed from 220 to 420 ms, and B changed from 1600 ms with N=3 K=-1 to 180 ms with N=2 K=0. Accepted operations retained the old settings. The original early Configure attempt and explicit incomplete closure are preserved. |
| J05 | PASS | Pause and Resume retained the batch. Stop reconciled owned work and left queued inventory without fabricated verdicts. A fresh batch used distinct batch and part IDs. |
| J06 | PASS | Identical authenticated Start retained one batch; altered content under its ID was rejected. With the gateway gracefully stopped, the exclusive physical B fixture replayed the original result and rejected changed content. The heartbeat execution count advanced from 28 to 29 for the original operation and remained 29 after the repetitions. The gateway resumed using the preserved ledger after fixture closure. |
| J07 | PASS | The live authenticated broker/gateway rejected the stale gateway identity without admission or new work. The five station identity mismatches, covering boot, batch, run, job and part, were checked in the existing software fixture. No station packets were injected into the physical run for this case. |
| J08 | PASS | The independent authenticated MQTT client disconnected while B had accepted part 33. Dispatch paused 5.110 s after disconnect with the gateway and brokers running. Accepted work finished, reconnect stayed paused, and explicit Resume continued the same batch before safe Stop. |
| J09 | PASS | The follow-up verified a physical B reset while idle and an accepted-job reset with the corrected gateway. The interrupted job retained its unresolved disposition. Explicit recovery and Stop closed the old batch incomplete, and a fresh physical batch completed. The original blocked window and the pre-fix Stop failure are preserved. |
| J10 | BLOCKED | Windows Mobile Hotspot exposed no supported B-only disassociation and reassociation control. The hotspot remained up. Superseded by the [24 December tests](system-integration-final-network.md#j10-b-alone-loses-wi-fi), which passed for both the accepted-job and idle cases. |
| J11 | PASS | Busy transition and Production Start in Benchmark were refused. The existing operator USB ATR pilot received 16/16 within deadline. A returned to Production with a fresh boot, Windows refused a second COM3 owner, and a subsequent physical two-part batch completed. |
| J12 | PASS | Authorized controls produced separate receipt, admission and terminal messages. Mosquitto refused incorrect and anonymous connections and denied the authenticated station role's Start, which never reached command admission. Malformed MQTT was rejected. Counters stayed unchanged after the denials and the next authorized two-part batch rendered in the local browser over HTTP/WS. |

The initial J04 client submitted Configure after its local busy indicators
cleared, before the gateway's `can_edit` gate opened. The command ended
unresolved and the gateway held dispatch. The documented edit procedure now
waits for `can_edit` or the enabled operator control. The replacement batch
completed and the original evidence stayed in SQLite. The J01, J04 and J08
observation-script issues are retained separately from their verified physical
results. No station or gateway application code or timing settings changed
to achieve an acceptance result.

The combined baseline remains 245 Python tests and nine browser checks from
Batch 5I. The targeted J07 resilience suite reran seven tests successfully.
The Batch 5J broker audit passed 11 role and separation checks using the live
hotspot-bound listeners. The two original experiment ZIP hashes match the
previous evidence records. The closed joint snapshot and final acceptance
sheet are in `final-stopped-session/`.

## Retrospective packet annotations

Open `private/joint-original.pcapng` on the lab laptop. The stopped file
contains 49,906 packets across the hotspot and the Npcap loopback interface.
Its SHA-256 is
`e3467d26d9f90b896a2f04b0d8a9c284b0498cba775bcbc13fdce566bf0e05c3`.
Keep the original private. Use only the frames below or the redacted
`case-frame-index.json` and protocol indexes in `final-stopped-session/`.

| Evidence | Wireshark display filter | Annotation |
| --- | --- | --- |
| J01 physical inspection lifecycle | `tcp.port == 5001 && frame.number in {1425 1500}` | Label the request and B's received, accepted and completed messages for part 1. Those B messages share a TCP frame. Match the job ID in the J01 batch report. |
| J04 frozen and new settings | `tcp.port == 5001 && frame.number in {6181 6246 6539 6627 6681 6738 6740}` | Compare part 16's completion and part 17's completion around the confirmed configuration update. The report shows configuration versions and frozen values. |
| J06 original, duplicate and conflicting job | `tcp.port == 5001 && frame.number in {11097 11100 11102 11105 11106 11107 11108}` | Mark identical job IDs on the original and duplicate. Mark the changed part ID and B's error. The heartbeat execution counter is in the fixture report. |
| J08 local operator disconnect and continuation | `frame.number in {12978 12986 13609 13610 14286 14288}` | Mark the closing TCP pair for operator stream 41 and the new TCP handshake on stream 42. Identify the explicit Resume publications. Use the gateway status log for the 5.110 s lease expiry and pause. |
| J11 mode gating and USB pilot | `tcp.port == 1883 && mqtt.msgtype != 1 && frame.number in {44743 44930 45059 45090 45278}` | Mark the busy and idle Benchmark requests, pilot request, in-Benchmark Start and return to Production. Correlate the USB requests in the benchmark CSV; the Wireshark frames show operator controls. |
| J12 authenticated command lifecycle | `tcp.port == 1883 && mqtt.msgtype != 1 && frame.number in {46233 46243 46249 46297}` | Label the authorized Start, receipt, admission and terminal result. Use the downloaded two-part report for physical outcomes. |
| J12 broker rejection and browser | `(tcp.port == 1883 && mqtt.msgtype != 1 && frame.number in {46039 46049 46055 46063 46092}) || (tcp.port == 8080 && frame.number in {46189 46690 47232 48593})` | Mark the negative CONNACKs, malformed request rejection and unauthorized station publication. Correlate the station publication with its broker denial log and absent command record. The browser frames include HTTP 101 upgrades. |

Do not include CONNECT packets, expanded credential fields or the private
broker file in screenshots. The local browser screenshot is at
`J12/screenshots/edge-live-physical-idle.png`. Use the separate capture below
for J09. J10 has no physical interruption evidence.

Local evidence includes per-case command and state logs, downloaded batch
reports, the gateway SQLite ledger, A's raw serial trace, B's startup and
resource logs, and the original multi-interface packet capture. The capture
and provisioned image are held in the restricted `private/` directory. The
shared extracts omit MQTT CONNECT frames and do not include credentials.

After the original gateway stopped cleanly, independent read-only probes confirmed
both physical scopes closed and Idle. A reported Production on boot
`75963eeb12e64ef2e668008424a16def`. B retained boot
`5eb2de295ffb5ba5c03b07c56966228b`. The copied SQLite ledger passed
`PRAGMA integrity_check`.

## J09 follow-up and gateway correction

The follow-up is `build/batch5j-j09-20261223-035901Z/`. It started from a copy
of the previous closed ledger and retained the original Batch 5J evidence.
The idle reset changed B's boot and explicit Recover B restored ready Idle.
The next reset physically interrupted accepted part 42. The gateway held
dispatch and recorded the old job unresolved. Stop then failed because it
attempted to query the old run after binding B's replacement boot. The
original observation timeout, failed Stop, closed-process database snapshot,
and gateway restart are preserved. The normal orphan-scope control closed
A's idle scope before new dispatch.

Gateway commit `89ef75158e7d5f6806c844488469d5aeaf36a127` skips Stop's
result lookup for a station whose replacement boot has fenced the old run.
Unresolved jobs stay in the original batch. The A and B native restart
regressions reproduced the same Stop failure before the change and both
passed afterward. The production suite passed all 73 tests in 55.015 s.
The first operator run reported three timing failures during host power
transitions and logged large event-loop stalls. Its isolated rerun passed
all 38 tests in 71.726 s with the same deadlines. Both outputs and the
corresponding host power-event timestamps are retained under `J09/application/`.

During the retest, B was reset after accepting part 44 with a configured
60 s inspection. The gateway kept its existing completion window and
observed the job as unresolved about 62.15 s after acceptance. The capture
contains one INSPECT, the acceptance, and no completion or replay for that
job. Explicit Recover B and Stop closed the batch incomplete. A new
two-part batch completed with A on its existing boot and B on
`ac372e64fcc17ce5dac999aeb13cae24`. Independent final probes confirmed both
stations idle and closed. The stopped SQLite ledger passed integrity checks.

Open the follow-up `private/joint-original.pcapng` for these annotations.
Its SHA-256 is
`c525301d2610b31a0fd7b415c19b9a3e77c6a282b7cd2d903f6505a33457354b`.

| Evidence | Wireshark display filter | Annotation |
| --- | --- | --- |
| J09 idle reboot | `tcp.port == 5001 && frame.number == 1981` | Mark the first heartbeat on the new boot and correlate the B UART boot line. |
| J09 accepted-job retest | `tcp.port == 5001 && frame.number in {30014 30054 39790 39843}` | Mark the part 44 request and acceptance, the old TCP connection reset, and the heartbeat under the new B boot. Correlate the unresolved job and explicit incomplete closure using `j09-verified-result.json` and the downloaded report. |

Use `final-stopped-session/acceptance-record-with-j09.csv` for the combined
11 PASS and one BLOCKED results. J10, separate-PC connectivity and actual
operator LAN loss remain the follow-up items.
