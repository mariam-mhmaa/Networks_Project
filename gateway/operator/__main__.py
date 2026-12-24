"""Host the existing toy-workshop screen and real serial/TCP gateway."""
import argparse
import uvicorn
from gateway.production.client import AClient
from gateway.inspection.carriers import PROFILES, make_inspection_client
from gateway.production.coordinator import BatchGateway
from .server import create_app
from .service import OperatorService
from .evidence import EventLog
from .mqtt import OperatorMqtt
from .mode import Modes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("serial_port", help="identified A port, for example COM5")
    p.add_argument("inspection_host", help="B's current IPv4 address")
    p.add_argument("--inspection-port", type=int)
    p.add_argument("--inspection-protocol", choices=PROFILES, default="tcp")
    p.add_argument("--inspection-ca", help="PEM CA for the gateway MQTT connection")
    p.add_argument("--payload-key", help="bonus: file with the AES-256 key shared with B (MQTT inspection only)")
    p.add_argument("--operator-mqtt-host")
    p.add_argument("--operator-mqtt-port", type=int, default=1883)
    p.add_argument("--operator-mqtt-ca", help="PEM CA for TLS broker authentication")
    p.add_argument("--mqtt-operator-id", default="OP-MQTT")
    p.add_argument("--benchmark-output", help="enable integrated A transitions and store benchmark evidence here")
    p.add_argument("--benchmark-station-host")
    p.add_argument("--benchmark-broker-host")
    p.add_argument("--benchmark-broker-port", type=int, default=1883)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--state-file", required=True)
    p.add_argument("--operator-stale-seconds", type=float, default=5.0)
    p.add_argument("--serial-trace", "--events", dest="serial_trace", default="serial.local.jsonl",
                   help="append-only raw A serial trace (--events remains a compatible alias)")
    args = p.parse_args()
    ports = (args.port, args.operator_mqtt_port, args.benchmark_broker_port, args.inspection_port)
    if any(port is not None and not 1 <= port <= 65535 for port in ports):
        p.error("Ports must be in 1..65535")
    if args.payload_key and args.inspection_protocol != "mqtt":
        p.error("--payload-key requires --inspection-protocol mqtt")
    cipher = None
    if args.payload_key:
        from gateway.inspection.secure import Cipher
        cipher = Cipher.from_file(args.payload_key)
    capture = EventLog(args.serial_trace)
    factories = {"A": lambda: AClient(args.serial_port, log=capture.serial_logger()),
                 "B": lambda: make_inspection_client(args.inspection_protocol, args.inspection_host,
                                                     args.inspection_port, ca=args.inspection_ca, cipher=cipher)}
    core = BatchGateway(factories["A"](), factories["B"](), queue_capacity=1, full_policy="block", ledger_path=args.state_file)
    service = OperatorService(core, factories=factories, lease_s=args.operator_stale_seconds, evidence=capture)
    service.inspection_protocol = args.inspection_protocol
    if cipher:
        from .device import DeviceMonitor
        service.device = DeviceMonitor(args.inspection_host, args.inspection_port or 1883, cipher)
    if args.benchmark_output:
        service.modes = Modes(args.serial_port, args.benchmark_output, station_host=args.benchmark_station_host,
                              broker_host=args.benchmark_broker_host, broker_port=args.benchmark_broker_port)
    mqtt = (OperatorMqtt(service, args.operator_mqtt_host, args.operator_mqtt_port,
                         ca=args.operator_mqtt_ca, operator_id=args.mqtt_operator_id)
            if args.operator_mqtt_host else None)
    try:
        capture.emit("gateway","server_started",{"gateway_id":service.gateway_id,"serial_port":args.serial_port,
            "inspection_host":args.inspection_host,"inspection_port":core.b.client.link.port,
            "listen_host":args.host,"listen_port":args.port})
        print("Application history: " + core.b.ledger.path, flush=True)
        print("Raw A serial trace: " + str(capture.path), flush=True)
        uvicorn.run(create_app(service, mqtt), host=args.host, port=args.port, workers=1, ws_max_size=4096)
    finally:
        capture.close()


if __name__ == "__main__": main()
