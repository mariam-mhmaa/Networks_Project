# MCT431 Milestone 2 benchmark workflow

The gateway runner schedules raw ATR requests and records the first valid reply, deadlines, duplicates and errors. Each driver owns its I/O and frame timestamps. ESP32 A runs independent enabled responders with one shared ATR validator. Milestone 1 production and ESP32 B remain on their existing applications. Operator mode selection and inspection migration belong to later integration.

| Component | Location and role |
| --- | --- |
| ATR | `gateway/benchmark/atr.py` and `shared/benchmark/atr.c` define the deterministic wire record. |
| Driver and runner | `gateway/benchmark/drivers/`, `execution.py`, `runner.py` and `tracking.py` connect, pace and account for observations. |
| Firmware | `stations/benchmark/firmware/main/` contains UART, TCP, UDP, MQTT, Modbus and optional read-only diagnostic tasks. `benchmark_respond` validates and echoes unchanged bytes. |
| Campaign and analysis | `campaign.py` reserves unique test IDs and preserves attempts. `analysis.py` recomputes metrics from CSV observations and produces tables and figures. |

## Prerequisites and firmware

Use Python 3.11+, the existing pyserial dependency for USB serial, and ESP-IDF 6.1 for the ESP32 build. The MQTT and Modbus adapters use bounded subsets implemented with the existing socket APIs and need no additional Python packages. Hardware MQTT needs a reachable MQTT 3.1.1 broker such as Mosquitto. The repository includes its isolated-lab example configuration and tests a localhost broker fixture in software.

1. Close any process using A's serial port, identify A in Device Manager, and keep B on its existing firmware.
2. Open an ESP-IDF PowerShell from the repository root and run:

   ```powershell
   Set-Location stations/benchmark/firmware
   idf.py set-target esp32
   idf.py menuconfig
   ```

3. In **Benchmark A**, enable the required transports. Serial is UART0 at 115200 baud, 8N1. For network profiles, enable Wi-Fi and enter your isolated WPA2 hotspot settings. Enable MQTT and Modbus separately. Enter the broker's IPv4 address, port 1883 and topic device `a` for MQTT. Leave TCP at 5101, UDP at 5102, Modbus TCP at 1502 and diagnostic UDP at 5103 unless the setup needs different unused ports. Save credentials in the ignored local `sdkconfig` and keep the associated build outputs private.
4. Replace `COM5` with A's port, build and flash the separate benchmark app, and return to the repository root:

   ```powershell
   idf.py build
   idf.py -p COM5 flash
   Set-Location ../../..
   ```

   Leave the serial monitor closed. Use the hotspot's client list to find A's IPv4 address. Restore the separate production A firmware before resuming physical Milestone 1 operations.

## Broker setup

On an isolated lab network, copy the [Mosquitto example](examples/mosquitto-benchmark.conf) outside the repository. For localhost testing keep its loopback listener. For an ESP32 pilot, replace that bind address with the broker machine's hotspot IPv4 address. Start the existing broker installation with `mosquitto -c <path-to-copy> -v`. The example uses anonymous access and no persistence for short-lived benchmark sessions. Restrict the listener to the lab interface and keep it off shared or public networks. The benchmark MQTT connection is plain TCP. If your lab broker requires credentials, use temporary lab credentials, set the gateway's `MCT431_MQTT_USERNAME` and `MCT431_MQTT_PASSWORD` environment variables, and use A's local MQTT fields. Operator-command authorization is a separate integration task. [Mosquitto configuration manual](https://mosquitto.org/man/mosquitto-conf-5.html).

The [protocol contract](benchmark-protocols.md) specifies the MQTT topics, QoS behavior and Modbus register map. The [three basic paths](benchmark-transports.md) describe serial, TCP and UDP framing, OS handoff and early ROM output.

## Physical pilots

Replace `COM5`, A's example IP `192.168.4.2`, and the broker's example IP `192.168.4.1`. Give repeat pilots fresh IDs and output directories. The optional `--diagnostic-host` points to A, including when `--host` points to the broker.

```powershell
python -B -m gateway.benchmark --physical --pilot --profile usb-serial --serial-port COM5 --messages 8 --test-id 401 --diagnostic-host 192.168.4.2 --output benchmark-output/serial-401
python -B -m gateway.benchmark --physical --pilot --profile tcp --host 192.168.4.2 --messages 8 --test-id 402 --diagnostic-host 192.168.4.2 --output benchmark-output/tcp-402
python -B -m gateway.benchmark --physical --pilot --profile udp --host 192.168.4.2 --messages 8 --test-id 403 --diagnostic-host 192.168.4.2 --output benchmark-output/udp-403
python -B -m gateway.benchmark --physical --pilot --profile mqtt-qos-0 --host 192.168.4.1 --messages 8 --test-id 404 --diagnostic-host 192.168.4.2 --output benchmark-output/mqtt0-404
python -B -m gateway.benchmark --physical --pilot --profile mqtt-qos-1 --host 192.168.4.1 --messages 8 --test-id 405 --diagnostic-host 192.168.4.2 --output benchmark-output/mqtt1-405
python -B -m gateway.benchmark --physical --pilot --profile modbus-tcp --host 192.168.4.2 --messages 8 --test-id 406 --diagnostic-host 192.168.4.2 --output benchmark-output/modbus-406
```

Use `--condition controlled-fault` for the standard plan or add `--fault-file <file.json>` to choose explicit faults. See [fault definitions](benchmark-faults.md). Brief outages close the gateway adapter, preserve absolute send slots, and fence older sequences. They measure logical reconnect recovery. Diagnostic samples bracket the whole run. A changed boot ID is reboot evidence across that bracket, while missing diagnostics leave the boot state unverified. A matching boot ID cannot prove the physical link stayed up. Serial-only configurations can omit the diagnostic host.

## Full matrix, resume and analysis

Copy [the physical campaign example](examples/benchmark-campaign.json) to a local JSON file. Edit its endpoints, choose an unused starting test ID and keep credentials separate. The default expands six profiles, three sizes, two rates, three repetitions, two conditions and 500 scheduled requests into 216 cells. Each extra named `fault_scenarios` entry expands the controlled condition independently. Use `profiles`, `payload_sizes`, `rates`, `repetitions`, `conditions`, `message_count` and `mode` to select subsets. For physical setup subsets use `physical-pilot`.

```powershell
python -B -m gateway.benchmark.campaign --config campaign.local.json --dry-run
python -B -m gateway.benchmark.campaign --config campaign.local.json --output benchmark-output/full --execute-physical
python -B -m gateway.benchmark.campaign --config campaign.local.json --output benchmark-output/full --execute-physical --resume
python -B -m gateway.benchmark.analysis --input benchmark-output/full --output benchmark-output/full-analysis
```

Use the same configuration when resuming. Completed and failed attempts remain intact. An aborted cell can resume in a fresh attempt directory with a new test ID, so actual IDs after a retry can differ from the dry-run plan. Campaign output contains `campaign.json` and `runs/<cell>-<test_id>/attempt.json`, plus `data/` where a run exported its schema 3 CSVs and manifest. To exercise the pipeline without a board, run the same commands with [the software example](examples/benchmark-software.json), a fresh output directory and without `--execute-physical`.

Analysis writes `per_run.csv`, `repetitions.csv` and labelled SVGs under `figures/`. The per-run table links to raw evidence and includes failed, aborted and pending work. Repetition comparisons average the per-run metrics of complete runs and report how many samples contributed to each mean. Evidence modes, conditions, fault scenarios, rates and sizes stay separate. Undefined metrics stay blank.

## Timing and evidence

RTT is validated application receive time minus local handoff time. MQTT uses PUBLISH handoff and application reply, and Modbus includes the staging write, commit and matching read. Mean, median, nearest-rank p95 and population SD use first valid responses, including late ones. Jitter is the mean absolute difference of neighboring valid RTTs in sequence order. Goodput is unique valid payload bytes divided by the observation duration. Success is replies within deadline divided by scheduled requests. Achieved rate is `(handoffs - 1) / (last handoff - first handoff)`. Missing, late and unsent requests are distinct. A missed slot remains in the data, including when serialized Modbus cannot sustain the requested rate. [Measurement definitions](benchmark-design.md).

Keep each run's manifest and CSVs, the firmware version, and original captures:

- Serial. Retain the CLI output, received ATR hex in `events.csv`, and the COM and baud metadata. Use a passive serial trace for on-wire SLIP bytes.
- Wi-Fi. Capture the hotspot interface. Use `tcp.port == 5101`, `udp.port == 5102`, `tcp.port == 1883 && mqtt`, or `tcp.port == 1502`, with the appropriate `ip.addr == <address>` filter. For Modbus on port 1502, use Wireshark **Decode As → Modbus/TCP** if needed. Preserve the original `.pcapng`.
- Faults. Capture `udp.port == 5103` if taking diagnostic snapshots, plus the data path. Record externally observed reboots or link changes and their times separately from logical adapter interruptions.

Development verification passed 47 benchmark tests on Windows and WSL, completed a twelve-cell software campaign with resume, and linked all enabled responders and diagnostics with ESP-IDF 6.1 using build-only Wi-Fi values. Actual serial hardware, Wi-Fi links, Mosquitto interoperability and end-to-end timing need a physical pilot. Native Milestone 1 suites require the missing MSVC environment, operator integration requires `httpx`, and the browser unit tests require Node. A legacy inspection controller timing check failed in a previous combined run and passed in isolation. It passed again in the Batch 4 rerun.
