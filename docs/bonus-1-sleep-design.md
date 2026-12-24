# Bonus 1: safe idle and sleep design

Status: early design notes, kept for reference. The implemented version is in
[bonus.md](bonus.md). At the time: do not enable power management, change firmware, or flash
either board before joint mandatory-system acceptance. The TA notes supplied
by the user, [page 1](../reference/Notes_261222_082208.pdf), ask for automatic
Idle/Deep Sleep after sensor failure, network loss or prolonged inactivity,
power conservation, reduced network flooding, and safe resumption after recovery.
The notes give no numeric timeout or current target. Values below are proposed
engineering settings, not requirements or measurements.

## Recommended architecture

Use a station availability controller alongside the existing application
states. Retain Idle/Running/Paused/Fault and the operation history. Availability
is Awake, SafeHold, Quiescing, Sleeping or Waking. Implement on B first after
integration; agree the A/USB and operator changes with their owner. Default
the feature off in the validated build and keep benchmark measurements awake.

| Trigger | Immediate action | Safe power action | Recovery |
|---|---|---|---|
| No useful application work for a configurable interval | Require no accepted job, pending command/result, unresolved scope or dispatch reservation | Prefer modem sleep with automatic light sleep; deep sleep only after identified gateway permission and confirmed scope closure | Restore fresh readiness before accepting work |
| Wi-Fi disconnected | Gate new admissions; preserve accepted timer and cached results; bounded reconnect backoff | Keep RAM and progress during accepted/open work; deep sleep is forbidden while history may still be needed | Same-boot QUERY/reconciliation, then readiness |
| Simulated sensor fault | Report a named diagnostic fault; do not invent a product FAIL | SafeHold; finish owned work only if the documented simulation permits; otherwise retain explicit uncertainty | Clear diagnostic fault and validate readiness |

There are no physical inspection sensors in the mandatory simulation. A later
test-only fault flag can demonstrate the sensor-failure trigger; label it
injected software evidence. It is not a physical sensor measurement.

```mermaid
stateDiagram-v2
    Awake --> SafeHold: Network/fault event; gate new work
    Awake --> Quiescing: Inactivity and gateway permission
    SafeHold --> Awake: Fault cleared; same-boot reconciliation
    SafeHold --> Quiescing: No active work; all evidence settled; scope closed
    Quiescing --> Awake: New work or admission race
    Quiescing --> Sleeping: Final admission check; wake source armed
    Sleeping --> Waking: Timer or approved wake GPIO
    Waking --> Awake: Network and protocol ready; scope reconciled
    Waking --> SafeHold: Readiness failed
```

## Light sleep versus deep sleep

Espressif documents RAM retention across light sleep and RAM loss across deep
sleep. Explicit sleep powers down Wi-Fi connections; modem sleep combined
with automatic light sleep is the supported connection-preserving approach.
RTC timer and appropriate RTC GPIO sources can wake from deep sleep; GPIO and
supported UART wake are light-sleep options. Deep sleep cannot wake simply
because a TCP request arrived. [Sleep modes, ESP-IDF 6.1.1](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32/api-reference/system/sleep_modes.html).

Recommend automatic light sleep for normal idle B, with driver modem sleep
and a conservative minimum-listen policy. It preserves application RAM and
avoids treating every idle period as a new station boot. Enable CONFIG_PM_ENABLE
and tickless idle only in the later bonus configuration. Acquire
ESP_PM_NO_LIGHT_SLEEP during accepted work, recovery, OTA and critical UART
transactions; balance every acquisition/release. Configure with esp_pm_configure.
Do not install a manual timer wake source alongside automatic light sleep,
which owns its timer scheduling. [Power management](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32/api-reference/system/power_management.html).

For an explicit deep-sleep demonstration, close the run and receive a bounded
identified sleep permit, flush outcomes/logs, stop networking, arm a periodic
RTC wake and an approved RTC-capable button, then enter deep sleep. On wake,
regenerate boot_id, reconnect and require a new run/configuration. Restore only
versioned preferences, never RAM job records or permission to replay work.
RTC-retained hints are not a durable execution journal and are not valid after
arbitrary power loss. Persisting accepted operations would need a separately
designed transactional journal, outside this minimum bonus proposal.

## Detection, admission and communication

Maintain last_useful_activity using accepted configuration/control/job and
completed work, rather than routine heartbeat/poll traffic. An active recovery
query or unacknowledged result still blocks explicit sleep. Suggested starting
idle interval: 30 s, adjustable for the demonstration. A local atomic admission
gate must recheck active work after gateway permission; a raced request cancels
quiescing rather than disappearing into sleep.

On WIFI_EVENT_STA_DISCONNECTED, schedule reconnect attempts rather than looping
inside the event handler. Proposed delays: 1, 2, 4, 8, 16, then at most 30 s,
with bounded jitter and a finite attempt window before low-rate safe retries.
Log attempts and actual traffic. esp_wifi_connect is one connection attempt;
application reconnection policy is required. [Wi-Fi API](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32/api-reference/network/esp_wifi.html).

Current B polls at 20 ms, emits heartbeats and optional resource logs, and
immediately requests reconnect on a disconnect event. The current sdkconfig
has PM disabled. These are audit findings, not changes made here. Short polling
and logs may limit savings even after enabling automatic sleep. Optimize only
after baseline timing regression checks and measured current results.

A must not lose the opening ATR/SLIP frame to UART wake latency. A future
light-sleep design needs a wake preamble, readiness response and then the
unchanged framed request; the preamble is not an application command. Confirm
actual UART0 wake support, board wiring and first-byte behavior. A deep-sleep
plan needs a timer/GPIO wake, a new A boot and explicit USB/readiness recovery;
UART traffic is not a deep-sleep wake mechanism. No A changes are authorized now.

Keep gateway freshness checks active. For connection-preserving light sleep,
meet existing heartbeat/deadline budgets under the measured wake latency.
For explicit deep sleep, represent bounded planned unavailability only after
all work/scopes close; prevent dispatch until a fresh greeting and configuration.
Unexpected absence still faults. Automatic network/readiness recovery must not
silently resume an operator-paused batch or replay an unresolved old job.

## Later implementation and acceptance

1. Preserve mandatory baseline tags/images privately; agree gateway/A ownership.
2. Add feature-flagged availability logic and identified sleep admission/status.
3. Add policy tests for busy/recovery/OTA refusal, admission races, repeated
   fault events, bounded retry traffic and boot fencing. Re-run existing checks.
4. Build a bonus image only after mandatory acceptance, then test idle, active
   inspection, injected sensor fault, actual isolated Wi-Fi loss, restoration,
   timer/GPIO wake, repeated cycles and explicit gateway/operator recovery.
5. Require no lost accepted result, no duplicated execution, no fabricated
   success, no unsafe automatic dispatch, and correct fresh jobs after recovery.
6. Measure current at a stated boundary: whole development board USB input or
   isolated ESP32 supply, never conflate them. Use a logging power analyzer or
   calibrated shunt/current meter; record voltage, sample rate, averaging,
   wake peaks and duration. A slow USB meter may miss wake bursts; board LED,
   regulator and USB-UART current may dominate. Prevent a second USB supply
   from bypassing the meter. Compare awake idle, connected low-power idle and
   explicit deep sleep under equivalent conditions, with repeated cycles.

Report mean/peak current, wake-to-ready latency, repeated-cycle failures and
energy per idle/work cycle, E = integral(V(t) I(t) dt). Require observed energy
reduction greater than instrument uncertainty and no correctness regression.
Do not quote chip datasheet current as measured board consumption. Actual
current, achievable savings and sleep/wake reliability remain unmeasured.

Clarify with the TA whether either Idle or Deep Sleep satisfies the slash in
the rubric, and whether both stations must demonstrate the feature. The design
supports a safe explicit deep-sleep path without making it the default during
an open production batch.
