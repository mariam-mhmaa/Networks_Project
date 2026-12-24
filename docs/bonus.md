# Bonus features

All bonus work is on the branch `milestone2/bonus`. ESP32 B's bonus code is
compiled only with `CONFIG_INSPECTION_BONUS`; without it the accepted firmware
is built as before. Evidence is in `docs/bonus-evidence`. Tests were run on
24 December 2026 with both real ESP32 boards on the `roaa` hotspot.

| Bonus | Result |
|---|---|
| 1. Idle / deep sleep | Done and tested on the board |
| 2. Two isolated networks | Not claimed. Optional code exists, switched off and never tested |
| 3. Payload encryption | Done and tested on the board |
| 4. Wireless firmware update | Done and tested on the board |
| 5. Interactive dashboard | Done |

## 1. Sleep

| Cause | What B does | How it resumes |
|---|---|---|
| 120 s without work | Announces it, then deep-sleeps 20 s | Listens 15 s after waking, sleeps again if nothing is asked |
| Sensor failure | Finishes the current part, reports it, sleeps 10 s at a time | Checks the sensor at each wake and takes work again once it is repaired |
| Gateway unreachable for 30 s | Sleeps 10, 20, 40, then 80 s | Reconnects at a wake; the counter resets once online |

- **Deep sleep** is used only when no batch is open, because it clears B's memory.
- **Light sleep** (radio off, memory kept) is used while a batch is open, so results are not lost.
- Wi-Fi retries back off from 0.5 s to 8 s instead of repeating immediately.
- After a sleep that B announced, the gateway reconnects without an operator.
  An unexpected restart still needs "Confirm restarted B".

The project has no physical inspection sensor. A failure is simulated from the
dashboard, or by connecting GPIO 27 to GND (this wire was not tested). The
network drop was made by stopping the message broker, so Wi-Fi itself stayed up.
Current consumption was not measured.

## 3. Encryption

Every message between B and the gateway is sealed with AES-256-GCM:
`nonce (12 bytes) | ciphertext | tag (16 bytes)`. The topic name is
authenticated with it. A message that was changed, or made without the key, is
ignored. Sleep and update commands also carry B's boot ID and a rising number,
so a recorded command cannot be used again. The MQTT login and topic names are
not hidden. The key is in private files only, never in Git.

## 4. Wireless update

The dashboard sends the new application in 1024-byte encrypted pieces. B writes
it to its unused slot, checks it, and restarts into it. The new version is kept
only after it reaches the gateway's broker; otherwise B returns to the old one.

One USB write was needed first, to give B two application slots
(`partitions_ota.csv`) and a bootloader that supports going back.
B was still powered by the laptop's USB cable during the tests, but the update
itself used Wi-Fi only.

## 5. Dashboard

The gateway now opens a new dashboard, designed like an industrial control screen.
The screen stays grey while the line is healthy. Yellow means paused, and red
means a failed part, a fault or a lost device.

- **Production line:** each part moves from A through the queue to B and its result.
  A timeline shows how long every part was produced, waited and inspected, so the
  slowest station is visible. Clicking a part shows its rule, IDs and acknowledgements.
- **Benchmark:** starts a run, plots every reply against the 250 ms limit and
  compares it with the 216-run campaign.
- **ESP32 B:** sleep, sensor failure, Wi-Fi signal, encrypted bytes and the wireless update.
- **Batch history:** the timeline and message record of any saved batch.

The Milestone 1 screen is unchanged and is still served at `/workshop`.

## Files

| File | Purpose |
|---|---|
| `stations/inspection/main/bonus.c` | Sleep, encryption, update and Wi-Fi retry on B |
| `gateway/inspection/secure.py` | The same encryption in the gateway |
| `gateway/operator/device.py` | B's status, commands and updates |
| `operator_ui/dashboard.html`, `dashboard.js`, `dashboard.css` | New dashboard |
| `gateway/operator/tests/test_device.py` | Software tests |

Start the gateway with `--inspection-protocol mqtt --inspection-port 1883
--payload-key <private key file>`.
