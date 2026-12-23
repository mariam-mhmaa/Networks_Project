# Isolated ESP32 B Wi-Fi interruption feasibility

Decision: BLOCKED with the available equipment. The user confirmed only the
existing iPhone hotspot is available. The Windows inventory has Wi-Fi up,
Ethernet disconnected and Bluetooth PAN disconnected; this inventory cannot
establish that a separate configurable AP exists. No network setting or board
firmware was changed and no successful campaign/reboot experiment was repeated.

Turning off the hotspot, switching off gateway Wi-Fi, rebooting B, closing its
TCP socket or blocking TCP 5001 does not establish the requested same-boot
Wi-Fi interruption with uninterrupted gateway/operator service. An IP firewall
block can leave B associated; call that IP-path loss, not Wi-Fi disassociation.

## Required equipment and topology

Obtain an owned/authorized 2.4 GHz WPA2 AP/router whose per-station controls
both disconnect B and prevent its immediate reassociation, with timestamped
association logs. A button called Pause may block only Internet traffic; verify
its semantics. Connect gateway/operator by Ethernet or an unaffected SSID/client
path, and B to the controlled AP. Keep the gateway/operator able to communicate
locally while B is blocked. Internet access is unnecessary. A spare second
hotspot/AP dedicated only to B can work with a wired gateway path, but requires
approved connectivity/configuration changes; the current single hotspot is
insufficient. Do not install new firmware solely to simulate this evidence.

Keep B's USB power/serial connection stable, with no DTR/reset toggles during
the outage. Record B's MAC locally for AP targeting; redact it if required in
submission screenshots. Use AP association and B WIFI_EVENT_STA_DISCONNECTED /
reassociation serial events as physical-layer evidence, not socket failure alone.

## Proposed test procedure when equipment is available

1. Stop production/evaluators, discover current endpoints, confirm B idle and
   scope closed. Start original Wireshark and serial captures; record firmware,
   boot ID, run, config, execution count and stable operator/gateway connectivity.
2. Idle-loss trial: block/disassociate only B at the AP, log the action time,
   verify B's disconnect event, and retain at least 5 s of outage beyond the
   gateway heartbeat age. Continuously log gateway/operator heartbeat or local
   connection checks so their availability is evidenced.
3. Restore B access without power cycling. Require the same boot ID, recorded
   reassociation/IP, fresh station greeting and no unsolicited execution. Apply
   a fresh run configuration; complete a matching job and close the scope.
4. Accepted-job trial: use a long inspection (for example 10 s), wait for the
   identified ACCEPTED, then block B. Keep outage shorter than the configured
   operation budget for the first recovery test; make a separate longer outage
   test for explicit bounded uncertainty. Record actual fault time and duration.
5. Restore access with the same B boot. Recover the original immutable job by
   bounded controller/query, not a new ID. Require the same result/part/scope and
   one execution. If the deadline expired or result cannot be validated, retain
   UNRESOLVED and reconcile explicitly; never mark a technical error FAIL.
6. Verify fresh work after reconciliation, duplicate replay without an execution
   increment, absence of stale-result acceptance and closed idle readiness.
7. Preserve failed attempts, exact action/detection/restore/completion times,
   AP and B logs, original captures, evaluator events and final accounting.

Pass requires: B actually disassociated, gateway/operator remained available,
boot unchanged, deadlines/retries bounded, original work accurately accounted,
no duplicate execution or false completion, and fresh work/readiness after
recovery. A changed boot invalidates the same-boot Wi-Fi case. A result completed
before the planned interruption invalidates that in-flight fault sample.

Use a dedicated physical fixture with AP action markers and a timestamped
gateway/operator liveness trace when equipment becomes available. The existing
logical-reconnect evaluator is a baseline, not sufficient proof of AP loss.
These standalone tests do not replace J10 on the complete production system.
