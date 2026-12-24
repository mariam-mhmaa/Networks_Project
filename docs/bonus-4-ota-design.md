# Bonus 4: OTA design and flash budget

Status: early design notes, kept for reference; the implemented version is in
[bonus.md](bonus.md). At the time: no firmware, sdkconfig, partition table or bootloader is
changed or flashed. The [TA notes, page 2](../reference/Notes_261222_082208.pdf)
require wireless firmware updates without a physical USB connection. Initial
OTA-capable provisioning is a separate later operation; the demonstration
itself must use network transfer and independent board power.

## Current configuration and admission gates

Both the tracked legacy A sdkconfig and local validated B sdkconfig select
2 MB flash, single factory application, partition table at 0x8000 and rollback
disabled. B's flash arguments also say 2MB; its image is 805,536 bytes. The
current integrated A binary is not present locally, so its exact size must
come from its owner. Earlier integration evidence says it fits a 1 MiB slot;
that is a conservative bound, not a new size measurement. These settings do
not prove either chip's physical capacity is 2 MB or 4 MB.

Before later implementation, confirm both chips' physical flash capacity and
revision from owner records or a separately scheduled read-only flash-ID step
that may reset the board. Do not perform that serial operation during baseline
work. Do not select 4 MB merely to silence a partition-size error.

## Proposed 4 MiB layout

The draft CSV in `docs/examples/ota-4mb-design.csv` is a design artifact, not
selected by either build. It retains the current NVS/PHY ranges, adds otadata,
and gives two equal OTA slots; it has no factory rescue app. ESP-IDF requires
otadata and at least two app slots. App offsets must be 64 KiB aligned, data
sector aligned. [Partition tables](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32/api-guides/partition-tables.html).

| Region | Offset | Size | Exclusive end |
|---|---|---|---|
| NVS | 0x9000 | 0x6000 | 0xF000 |
| PHY | 0xF000 | 0x1000 | 0x10000 |
| OTA selection | 0x10000 | 0x2000 | 0x12000 |
| Alignment gap | 0x12000 | 0xE000 | 0x20000 |
| ota_0 | 0x20000 | 0x1E0000 | 0x200000 |
| ota_1 | 0x200000 | 0x1E0000 | 0x3E0000 |
| Coredump reserve | 0x3E0000 | 0x10000 | 0x3F0000 |
| Application data reserve | 0x3F0000 | 0x10000 | 0x400000 |

Flash total is 0x400000 = 4,194,304 bytes. Each application slot is 1,966,080
bytes (1.875 MiB). The range below 0x9000 is reserved for the existing bootloader
and partition-table placement; ensure the later TLS/rollback bootloader still
fits before 0x8000. A larger bootloader requires revisiting all fixed offsets.

| Known image/bound | Bytes | Headroom in each proposed slot |
|---|---:|---:|
| B custom TCP measured image | 805,536 | 1,160,544 |
| B MQTT measured image | 806,816 | 1,159,264 |
| B Modbus measured image | 806,240 | 1,159,840 |
| A conservative 1 MiB upper bound | 1,048,576 | 917,504 |

Headroom is arithmetic for current images, not proof that TLS/OTA images fit.
Require actual final signed/padded BIN size <= slot size, with a proposed
64 KiB growth reserve. Signatures/padding must be included. For example, a
secure-boot-v2 style 64 KiB rounding plus a 4 KiB block would bring current
B TCP to 856,064 bytes; whether that signing mode is applicable depends on
chip revision and security configuration. [Image format](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32/api-reference/system/app_image_format.html).

If hardware is only 2 MiB, this 4 MiB layout is invalid. A conditional fallback
has ota_0 at 0x20000 and ota_1 at 0x100000, each 0xE0000 = 917,504 bytes,
ending at 0x1E0000. B TCP then has only 111,968 bytes before added TLS/OTA;
even the A 1 MiB bound exceeds that slot. Require measured images and margins
or different hardware; do not claim the fallback is feasible for A today.

The first conversion moves the app from 0x10000 to 0x20000. It needs planned
initial provisioning and recovery media after mandatory acceptance; the old
application cannot be made OTA-capable by sending a new app alone. Never OTA
replace the partition table or bootloader in this minimum design.

## Maintenance workflow and API choice

Retain the four application states and add an explicit maintenance availability
gate. Admit an identified UPDATE only when no active/accepted work, queue,
reservation, open run, unresolved result, pending configuration or benchmark
exists. Acquire the same exclusive maintenance/sleep lock locally and at the
gateway; cancellation before finalization returns to readiness checks. Apply
on B first; A and operator changes require owner coordination after integration.

```mermaid
stateDiagram-v2
    Ready --> Maintenance: Authenticated update; scopes closed
    Maintenance --> Download: Compatible version/target and slot budget
    Download --> Ready: Interrupted/invalid download; old app retained
    Download --> PendingBoot: Complete image validated; select inactive slot
    PendingBoot --> Verify: Restart; new boot ID; no production admission
    Verify --> Ready: B self-test and gateway readiness; mark valid
    Verify --> Rollback: Failed self-test or unconfirmed reboot
    Rollback --> Ready: Previous image; fresh boot/readiness
```

Use the advanced esp_https_ota sequence: begin, get_img_desc, perform in bounded
steps, is_complete_data_received, then finish on success or abort on failure.
Do not call finish after abort, or abort after finish. Pin the trusted server
root/CA, validate hostname and valid time, and reject plain HTTP or TLS errors;
do not disable certificate checks. [HTTPS OTA](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32/api-reference/system/esp_https_ota.html).

The lower-level alternative is esp_ota_get_next_update_partition, esp_ota_begin,
esp_ota_write, esp_ota_end and esp_ota_set_boot_partition. Enable
CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE in the later bootloader build. After a
new pending-verify boot, run bounded diagnostics, then mark valid using
esp_ota_mark_app_valid_cancel_rollback; on failure request rollback/reboot.
An unconfirmed reset must return to the previous known-good image.
[OTA and rollback](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32/api-reference/system/ota.html).

Stage only into the inactive app partition. Network/power failure during
download leaves the old selected image intact. Start with restart-from-zero
after failure; persistent resumable downloads add metadata complexity and are
not needed for the minimal bonus. Keep a finite download deadline and no
production work during maintenance. Never enable deep sleep during update.

## Version, integrity and trust

Use a release manifest containing target/project, hardware/revision bounds,
protocol/schema version, release version, byte count and SHA-256. Verify the
download against trusted manifest metadata and inspect esp_app_desc_t early.
Reject wrong board/project, oversize/truncated images, unsupported protocol,
same-version accidental replay and downgrades according to explicit policy.
SHA-256 detects mismatch; a checksum alone does not authenticate the publisher.
Use authenticated HTTPS and, for stronger publisher assurance, established
Espressif signed-image verification supported by the actual chip revision.

Do not enable secure boot, flash encryption, eFuse anti-rollback counters or
burn keys during this design stage. Those can change recovery possibilities.
Secure Boot v2 has ESP32 revision constraints. Keep private signing keys off
boards and Git; use the standard libraries rather than a custom crypto scheme.
[Secure Boot v2](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32/security/secure-boot-v2.html).

Every restart/rollback creates a new boot identity. Retain durable gateway
accounting and preferences compatible with both app versions; never reopen a
previous batch or resume an old RAM job. Defer irreversible NVS migration until
the new image is confirmed, or use a versioned reversible representation that
the rollback image can still read. A new boot must pass explicit discovery and
runtime configuration before production is admitted.

## Concrete later implementation sequence

1. Complete joint mandatory acceptance and archive the working source/images.
2. Resolve physical flash/revision and current A image size; run the offline
   layout audit and ESP-IDF partition generator; agree migration/recovery plan.
3. Add a separate feature-flagged maintenance manager, secure update client,
   manifest checks, progress/results and boot diagnostics. Keep carrier topics
   and job contracts intact. Agree shared/operator admission changes first.
4. Build both old-known-good and candidate images; enforce slot/growth budgets,
   bootloader placement and rollback configuration. Test admission and failures
   on host fixtures before any later authorized initial provisioning.
5. Provision OTA layout once on suitable hardware after the integration gate;
   record partition dump, hashes, versions and a tested wired rescue procedure.
6. Demonstrate a subsequent wireless update while powered independently, with
   USB data physically disconnected. Record HTTPS server log, device version/
   slot/boot/status before and after, bytes/hash, updater result and a fresh job.

| Later test | Acceptance criterion |
|---|---|
| Update requested during accepted job/batch/benchmark | Refused without changing app/slot or losing work |
| Valid authorized image | New version boots; diagnostics pass; mark valid; fresh configured job completes |
| Wrong target/version/hash, oversized or truncated image | Rejected; old image remains operational; no false success |
| Invalid server certificate or unauthenticated command | Refused/logged; no update admission |
| Link interruption during download | Old selected image still boots; explicit failure; bounded retry later |
| Power interruption during inactive-slot write | Known-good selected image boots; partial candidate not selected |
| Candidate diagnostic failure or reset before confirmation | Rollback restores prior image and compatible NVS; new boot; readiness re-established |
| Repeated valid update and rollback | No slot exhaustion, stale job replay or accounting corruption |

No successful OTA, new firmware size, power-failure tolerance or rollback
demonstration is claimed by this design. Capacity, A ownership, HTTPS hosting,
certificate provisioning, independent power and later firmware authorization
remain dependencies.
