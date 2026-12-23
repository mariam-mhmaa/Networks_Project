# System integration preflight

Use the `milestone2/system-integration` checkout. The two members should be present for physical acceptance. Run the [J01–J12 checklist](inspection-integration-checklist.md) in order and retain each attempt. The standalone A benchmarks, B comparison and Batch 5S operator evidence have their own original records.

## Prepare the attempt and identify hardware

Use the gateway PC, the operator PC or browser, two labelled USB data cables, stable power for both ESP32s, and an isolated WPA2 LAN. Provide an AP capable of isolating B alone for J10. Verify access to Wireshark/Npcap, private broker credentials, firmware identification evidence and enough space for packet captures and the SQLite ledger.

Create a fresh, ignored attempt directory from the integration checkout. Use the existing pinned Python 3.11 environment or install `requirements.txt` in a new local virtual environment.

```powershell
$python = (Resolve-Path '.venv/Scripts/python.exe').Path
$stamp = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmssZ')
$runDir = Join-Path (Get-Location).Path "inspection-output/joint-$stamp"
& $python -B -m gateway.inspection.prepare_integration --output $runDir
if ($LASTEXITCODE -ne 0) { throw 'Evidence directory preparation failed' }
$configPath = Join-Path $runDir '00-configuration/integration.local.json'
Copy-Item (Join-Path $runDir '00-configuration/integration.template.json') $configPath
Get-PnpDevice -PresentOnly -Class Ports | Format-Table Status,FriendlyName,InstanceId
[System.IO.Ports.SerialPort]::GetPortNames()
Get-NetIPConfiguration
```

Identify each board and its cable individually. Populate the local JSON with A's live serial port, B's serial log port, the gateway address, B's current DHCP address and the current broker addresses. Get B's address from the router's active leases or the `Wi-Fi connected; IPv4 address:` line in its serial log. Record the observed identities and image provenance under `01-preflight`. A's benchmark Wi-Fi IP is optional for a USB-only J11 pilot. Discover it only when A is in Benchmark mode if you elect a network pilot.

Use A's validated integrated image in Production and B's validated custom TCP image on port 5001. Verify that both boards can use the chosen lab LAN when their Wi-Fi applications are enabled. A's benchmark image also embeds its broker endpoint, which must be reachable on port 1884 for the MQTT benchmark profiles. Compare the local image provenance and running behavior with the kit hashes. Use read-back if exact on-board identity must be established. Request separate approval if an image or provisioned network setting needs updating.

## Start the brokers

Make two private Mosquitto configuration copies. Use the project [production example](examples/mosquitto-production.conf) with the [production ACL](examples/mosquitto-production.acl) and absolute paths to the existing private password file and ACL. Set its listener to the discovered isolated gateway address on 1883. Use the [benchmark example](examples/mosquitto-benchmark.conf) in a separate broker process, changing its listener explicitly to the discovered isolated address on **1884**. Record the two private configuration file paths under `operator_mqtt.private_broker_config` and `benchmark.private_broker_config` in the local JSON.

Set the gateway role in its own launch process using the secured credential source. The required variable names are `MCT431_OPERATOR_GATEWAY_USERNAME` and `MCT431_OPERATOR_GATEWAY_PASSWORD`. The operator CLI uses `MCT431_OPERATOR_USERNAME` and `MCT431_OPERATOR_PASSWORD`. Store no values in the run JSON or Git. Plain MQTT CONNECT can expose credentials in an original capture. Keep such captures private and share redacted extracts.

Run each listener in its own terminal. Set `$configPath`, `$runDir` and `$mosquitto` to the paths for this attempt on the gateway. The statements below use Mosquitto's configuration test option.

```powershell
$cfg = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
& $mosquitto -c $cfg.operator_mqtt.private_broker_config --test-config
if ($LASTEXITCODE -ne 0) { throw 'Production broker configuration check failed' }
& $mosquitto -c $cfg.operator_mqtt.private_broker_config -v 2>&1 |
  Tee-Object (Join-Path $runDir '02-gateway/production-broker.log')
```

```powershell
$cfg = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
& $mosquitto -c $cfg.benchmark.private_broker_config --test-config
if ($LASTEXITCODE -ne 0) { throw 'Benchmark broker configuration check failed' }
& $mosquitto -c $cfg.benchmark.private_broker_config -v 2>&1 |
  Tee-Object (Join-Path $runDir '03-benchmark/benchmark-broker.log')
```

Verify the two listeners and the idle B endpoint from the gateway before taking ownership. With both stations still idle, use a separate serial terminal for B's monitor at 115200. A's port remains exclusive to the gateway.

```powershell
$cfg = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
Get-NetTCPConnection -State Listen -LocalPort 1883,1884
Test-NetConnection -ComputerName $cfg.b.ip -Port 5001
& $python -m serial.tools.miniterm --raw $cfg.b.serial_port_for_logging 115200 2>&1 |
  Tee-Object (Join-Path $runDir '01-preflight/b-serial.log')
```

## Launch the gateway

Run from the integration checkout in a terminal holding the gateway role credentials. Use the attempt's own database, serial log and benchmark folder. If a gateway restart is part of an attempt, keep the database and serial trace and choose a new gateway console log.

```powershell
$cfg = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
if (-not ($cfg.a.serial_port -and $cfg.b.ip -and $cfg.gateway.listen_ip -and
          $cfg.operator_mqtt.host -and $cfg.benchmark.broker_host)) {
  throw 'Complete live endpoint discovery before starting the gateway'
}
if ($cfg.a.serial_port -eq $cfg.b.serial_port_for_logging) {
  throw 'A and B must have distinct serial assignments'
}
if (-not ($env:MCT431_OPERATOR_GATEWAY_USERNAME -and $env:MCT431_OPERATOR_GATEWAY_PASSWORD)) {
  throw 'Load the gateway MQTT role into this process'
}
$stationOption = @()
if ($cfg.benchmark.station_host) {
  $stationOption = @('--benchmark-station-host', $cfg.benchmark.station_host)
}
$gatewayLog = Join-Path $runDir $cfg.gateway.log_file
if (Test-Path -LiteralPath $gatewayLog) {
  $gatewayLog = Join-Path $runDir "02-gateway/gateway-$([DateTime]::UtcNow.ToString('yyyyMMdd-HHmmssZ')).log"
}
& $python -B -m gateway.operator $cfg.a.serial_port $cfg.b.ip `
  --inspection-protocol tcp --inspection-port 5001 `
  --host $cfg.gateway.listen_ip --port 8080 `
  --operator-mqtt-host $cfg.operator_mqtt.host --operator-mqtt-port 1883 `
  --benchmark-broker-host $cfg.benchmark.broker_host --benchmark-broker-port 1884 `
  --benchmark-output (Join-Path $runDir $cfg.benchmark.output_dir) @stationOption `
  --state-file (Join-Path $runDir $cfg.gateway.state_file) `
  --serial-trace (Join-Path $runDir $cfg.gateway.serial_trace) 2>&1 |
    Tee-Object $gatewayLog
```

Open `http://<live-gateway-address>:8080/` on the operator device. Check fresh A and B status, complete closed scopes, gateway Idle in Production, the controlling lease and connected operator MQTT before J01. If the gateway reports an old scope, retain the ledger and use the explicit recovery controls. Do not run the standalone B evaluator or a second A serial owner while this gateway is active.

## Capture and sign-off

Keep originals under the matching case directory. Use `tcp.port == 5001` for B's identity and application stages, `tcp.port == 8080` for browser traffic, and `tcp.port == 1883 && mqtt` for operator evidence. Retain A raw serial evidence and B serial timestamps. For MQTT benchmark evidence in J11 use `tcp.port == 1884`. Record admission, outcome, actual parameters, station boot IDs and evidence paths in the acceptance sheet. Preserve incomplete and failed outcomes. Capture-dependent work starts after recording is confirmed. Routine annotations can follow from the original files.

The joint session must account for all J01–J12 rows. Leave J10 blocked if the AP cannot disconnect B alone. The two members should agree on explicit fault timing for J09 and J10. No firmware flash is part of this preflight.
