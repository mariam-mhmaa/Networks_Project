"""Summarize captured carrier traffic without treating JSON bytes as wire bytes.

The input PCAPNGs remain the primary evidence. Counts include all IPv4/TCP
packets on the carrier port during each capture, including setup, ACKs,
retransmissions, polling, and idle protocol traffic.
"""

import argparse
import csv
import json
from pathlib import Path
import subprocess


PORTS = {"tcp": 5001, "mqtt": 1883, "modbus": 5502}
FIELDS = ("frame.interface_name", "ip.src", "ip.dst", "tcp.srcport",
          "tcp.dstport", "frame.len", "ip.len", "tcp.len",
          "tcp.analysis.retransmission", "tcp.flags.syn")


def classify(profile, source, destination, source_port, destination_port,
             station_ip, gateway_ip):
    if profile == "mqtt":
        if source == station_ip and destination == gateway_ip:
            return "station_to_broker"
        if source == gateway_ip and destination == station_ip:
            return "broker_to_station"
        if source == destination == gateway_ip:
            if destination_port == 1883:
                return "gateway_to_broker"
            if source_port == 1883:
                return "broker_to_gateway"
    else:
        if source == gateway_ip and destination == station_ip:
            return "gateway_to_station"
        if source == station_ip and destination == gateway_ip:
            return "station_to_gateway"
    return "unclassified"


def summarize_capture(run, tshark, station_ip, gateway_ip):
    report = json.loads((run / "inspection.json").read_text(encoding="utf-8"))
    profile = report["profile"]
    command = [str(tshark), "-r", str(run / "capture.pcapng"), "-Y",
               f"ip && tcp.port == {PORTS[profile]}", "-T", "fields"]
    for field in FIELDS:
        command.extend(("-e", field))
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    totals = {}
    for line in result.stdout.splitlines():
        values = line.split("\t")
        if len(values) != len(FIELDS):
            raise ValueError(f"Unexpected tshark row in {run}: {line!r}")
        interface, source, destination, src_port, dst_port, frame, ip, tcp, retrans, syn = values
        direction = classify(profile, source, destination, int(src_port), int(dst_port),
                             station_ip, gateway_ip)
        key = (direction, interface)
        counts = totals.setdefault(key, {"packets": 0, "frame_bytes": 0,
                                         "ipv4_bytes": 0, "tcp_payload_bytes": 0,
                                         "retransmitted_packets": 0, "syn_packets": 0})
        counts["packets"] += 1
        counts["frame_bytes"] += int(frame)
        counts["ipv4_bytes"] += int(ip)
        counts["tcp_payload_bytes"] += int(tcp)
        counts["retransmitted_packets"] += bool(retrans)
        counts["syn_packets"] += syn == "1"
    condition = ("command_checks" if report.get("mode") == "command_checks" else
                 "fault" if any(value is not None for value in
                                report.get("fault_targets", {}).values()) else "normal")
    return [{"run": run.name, "profile": profile, "condition": condition,
             "direction": direction, "interface": interface,
             "requested_jobs": report["requested_jobs"], **counts}
            for (direction, interface), counts in sorted(totals.items())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--station-ip", required=True)
    parser.add_argument("--gateway-ip", required=True)
    parser.add_argument("--tshark", type=Path, default=Path("tshark"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("use a new output file; preserve previous analysis")
    rows = [row for run in args.runs for row in summarize_capture(
        run, args.tshark, args.station_ip, args.gateway_ip)]
    if not rows:
        parser.error("no captured IPv4/TCP packets found")
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} direction/interface rows to {args.output}")


if __name__ == "__main__":
    main()
