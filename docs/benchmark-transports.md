# ESP32 A benchmark transports

This guide describes USB serial, TCP and UDP. See the [complete workflow](benchmark-workflow.md) for MQTT, Modbus, campaigns and analysis. The runner owns send pacing, deadlines and metrics. The drivers own framing, I/O and connection lifecycle. Firmware under `stations/benchmark/firmware` is a separate ESP32 A application. Its common responder validates each ATR with the Stage 1 C codec, echoes valid bytes unchanged and counts valid records, invalid records, framing errors and transmit errors. It runs no production jobs and emits no inspection verdicts. Each transport owns its counters. Firmware counters are available through optional UDP diagnostics and are never printed on the UART data channel.

| Path | Framing and behavior | Gateway time boundaries |
| --- | --- | --- |
| USB serial | UART0 over the board's USB-to-UART bridge. Default 115200 baud, 8N1, no flow control. Existing SLIP primitives handle escapes, partial frames and multiple frames per read. A single worker serializes open, reads, writes and close. Windows opens the port without sharing. POSIX also requests exclusive terminal ownership. | TX is the completed serial write of the entire SLIP frame. RX is complete SLIP extraction in the worker. Frames extracted from one read can share a timestamp. |
| TCP | Persistent IPv4 stream. A four-byte unsigned big-endian length precedes each 26–138 byte ATR. The receiver bounds reads and rejects invalid prefixes. A failure mid-frame ends the connection so a later message cannot be assigned to the corrupted stream. Default benchmark port 5101. | TX is acceptance of the whole framed record by the local socket API. RX is complete frame extraction, with publication serialized against any pending handoff. |
| UDP | One ATR per IPv4 datagram and no added prefix. The gateway checks the remote IPv4 address and UDP port. ESP32 A echoes to the sending endpoint. Oversized datagrams, wrong sources and invalid ATRs are recorded or rejected. Reordering and duplication are visible to the runner. Default benchmark port 5102. | TX is acceptance of the datagram by the local socket API. RX is datagram extraction and source check, with publication serialized against any pending handoff. |

The receive time is a gateway application observation. It includes OS buffering and scheduling. A write or send completion says only that the gateway's local I/O API accepted the frame. The validated ESP32 reply ends the RTT sample. Bounded frame sizes, finite write timeouts and socket buffers prevent unbounded per-frame buffering. The runner logs transport-level rejections separately from ATR corruption. A short serial write, connection failure or failed stream receive appears in events and affected request rows. Settings and effective gateway socket buffer values are saved in schema 3 manifests.

Serial and TCP reconnect within a run only for a configured logical fault. For an unplanned failed link, wait for A to be ready and use a new test ID and output directory. Opening a USB bridge can reset A even with DTR and RTS deasserted. The driver waits for the configured settle time, clears startup bytes and resets its own decoder. An ESP32 boot reset is not inferred from a reconnect. UDP has no connection handshake or application retries. Silence can mean loss, a wrong endpoint or a stopped board. If you intentionally introduce a physical fault, record it separately.

## Flash and check ESP32 A

1. Close any application using A's serial port, including the production gateway and serial monitor. Identify A's port in Device Manager and confirm that the selected board is A. Keep ESP32 B on its existing inspection firmware.
2. Open a PowerShell session with your existing ESP-IDF environment active. From the repository root, run:

   ```powershell
   Set-Location stations/benchmark/firmware
   idf.py set-target esp32
   idf.py menuconfig
   ```

   For serial only, leave Wi-Fi off. For TCP and UDP, go to **Benchmark A** and enable **IPv4 Wi-Fi benchmark services**. Enter the local WPA2 hotspot SSID and password. Keep TCP at 5101 and UDP at 5102 unless you need other unused ports. Use the local `sdkconfig` created by menuconfig for credentials. It is ignored by Git. Keep credentials out of `sdkconfig.defaults`. If you change the UART baud in menuconfig, supply the same baud to the gateway CLI.
3. Replace `COM5` with the port you identified, then build and flash the separate application:

   ```powershell
   idf.py build
   idf.py -p COM5 flash
   Set-Location ../../..
   ```

   Leave the serial monitor closed during a serial benchmark. A cold reset can still emit early ROM bytes before benchmark firmware starts. For Wi-Fi, find A's IPv4 address in the hotspot's client list and ensure the gateway can reach clients on that network.
4. From the repository root, run the desired four-message pilot. Replace `192.168.4.2` and `COM5` with your values. Choose a fresh output directory and test ID when repeating a run.

   ```powershell
   python -B -m gateway.benchmark --physical --pilot --profile usb-serial --serial-port COM5 --baud 115200 --messages 4 --rate 10 --test-id 301 --output benchmark-output/a-serial-301
   python -B -m gateway.benchmark --physical --pilot --profile tcp --host 192.168.4.2 --port 5101 --tcp-profile nodelay --messages 4 --rate 10 --test-id 302 --output benchmark-output/a-tcp-302
   python -B -m gateway.benchmark --physical --pilot --profile udp --host 192.168.4.2 --port 5102 --messages 4 --rate 10 --test-id 303 --output benchmark-output/a-udp-303
   ```

   Use `--payload-size`, `--rate`, `--deadline`, `--observation-window` and `--max-outstanding` to set the experiment. Network settings include `--connect-timeout`, `--io-timeout`, `--socket-buffer` and the optional UDP `--local-port`. The TCP socket profile is `nodelay` or `nagle` on the gateway. The ESP32 TCP server enables TCP_NODELAY. Inspect `requests.csv` for on-time replies and `events.csv` for transport and validation errors. A short pilot validates your setup but does not fill a 500-message matrix cell.

## Evidence to retain

- All transports. Keep the complete per-run output directory with the manifest, raw request and event CSVs, and summary. Record the firmware build identifier, run conditions and board identity alongside the outputs.
- Serial. Keep the CLI console output and `events.csv`, which logs received ATR bytes in `record_hex`. The manifest records the COM port, baud, 8N1 and timeout settings. For an independent wire trace use a passive UART capture or a USB capture tool you already have. Do not open a second serial reader. Retain binary bytes if available so SLIP escapes and CRC can be verified later.
- TCP. Start Wireshark capture on the gateway's Wi-Fi interface before the run. Use `tcp.port == 5101 && ip.addr == 192.168.4.2` as a display filter, substituting your port and address. Save the original `.pcapng`. Inspect connection setup, payload records and closure. Use stream reassembly because TCP packet boundaries can differ from ATR frame boundaries.
- UDP. Use `udp.port == 5102 && ip.addr == 192.168.4.2` on the gateway's Wi-Fi interface and save the original capture. Match request and response bytes by ATR test ID and sequence. Document whether any loss, size rejection or unexpected source appears in the event CSV.

Use the hardware pilot evidence to verify the board, path and setup before scheduling a physical matrix. This separate firmware is an intermediate step. For the eventual operator-selectable modes, integrate the responder behind an explicit mode boundary in A and have the gateway relinquish production ownership before starting a benchmark. Preserve production IDs, telemetry and job state independently from benchmark records and evidence.
