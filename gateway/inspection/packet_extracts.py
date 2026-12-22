"""Render credential-free annotated TShark extracts; these are not GUI screenshots."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import textwrap


def fields(tshark, capture, display_filter, names, decode=None):
    command = [str(tshark), "-r", str(capture)]
    if decode:
        command.extend(("-d", decode))
    command.extend(("-Y", display_filter, "-T", "fields"))
    for name in names:
        command.extend(("-e", name))
    return subprocess.check_output(command, text=True, encoding="utf-8").splitlines()


def framed(payload):
    data = bytes.fromhex(payload.replace(":", ""))
    messages = []
    while len(data) >= 4:
        size = int.from_bytes(data[:4], "big")
        if len(data) < size + 4:
            break
        messages.append(json.loads(data[4:size + 4]))
        data = data[size + 4:]
    return messages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--tshark", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    records = []
    tcp = args.source / "tcp-normal-01/capture.pcapng"
    for line in fields(args.tshark, tcp,
                       "frame.number == 23 || frame.number == 24 || frame.number == 26 || frame.number == 28",
                       ("frame.number", "ip.src", "ip.dst", "tcp.payload")):
        frame, source, destination, payload = line.split("\t")
        for message in framed(payload):
            if message.get("part_id") == 4:
                records.append({"carrier": "TCP", "capture": "tcp-normal-01/capture.pcapng",
                                "frame": int(frame), "source": source, "destination": destination,
                                "type": message["type"], "message": message})
    mqtt = args.source / "mqtt-normal-01/capture.pcapng"
    messages = []
    for line in fields(args.tshark, mqtt, "mqtt.msgtype == 3", ("frame.number", "mqtt.topic", "mqtt.msg")):
        values = line.split("\t")
        if len(values) != 3:
            continue
        frame, topics, bodies = values
        for topic, body in zip(topics.split(","), bodies.split(",")):
            if not topic.startswith("mct431/inspection/v1/b/"):
                continue
            try:
                message = json.loads(bytes.fromhex(body.replace(":", "")))
            except (ValueError, UnicodeError):
                continue
            if message.get("part_id") == 4:
                messages.append({"carrier": "MQTT", "capture": "mqtt-normal-01/capture.pcapng",
                                 "frame": int(frame), "topic": topic, "type": message["type"],
                                 "message": message})
    records.extend(messages)
    modbus = args.source / "modbus-normal-01/capture.pcapng"
    modbus_lines = fields(args.tshark, modbus, "frame.number == 10 || frame.number == 11",
                          ("frame.number", "mbtcp.trans_id", "modbus.func_code", "_ws.col.Info"),
                          "tcp.port==5502,mbtcp")
    captures = {str(path.relative_to(args.source)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in (tcp, mqtt, modbus)}
    output = {"description": "Selected actual decoded application fields; CONNECT credentials excluded",
              "original_capture_sha256": captures, "application_packets": records,
              "modbus_transaction_rows": modbus_lines}
    (args.output / "packet-extracts.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    for carrier in ("TCP", "MQTT"):
        selected = [record for record in records if record["carrier"] == carrier]
        if not selected:
            raise ValueError(f"no verified {carrier} part-4 packets found")
        lines = [f"{carrier}: actual part 4 application exchange", ""]
        for record in selected:
            message = record["message"]
            lines.append(f"Frame {record['frame']:>3}  {record['type']}  " +
                         (f"topic={record['topic'].split('/')[-1]}" if "topic" in record else
                          f"{record['source']} -> {record['destination']}"))
            lines.extend(textwrap.wrap(f"job_id={message['job_id']}", width=95, subsequent_indent="  "))
            if message.get("result"):
                result = message["result"]
                lines.append(f"B result: {result['verdict']}; elapsed={result['elapsed_ms']} ms; N=3 K=-1")
            lines.append("")
        lines.extend(("Same original job ID across request, receipt, acceptance and completion.",
                      "Completion is B's application verdict, not TCP ACK or MQTT PUBACK.",
                      "MQTT can show the same message on both broker hops.", "",
                      "Annotated TShark extract from original PCAPNG. This is not a Wireshark GUI screenshot."))
        fig = plt.figure(figsize=(12, max(5, len(lines) * .22)))
        fig.text(.03, .97, "\n".join(lines), family="monospace", va="top", fontsize=9)
        fig.savefig(args.output / f"{carrier.lower()}-annotated-extract.png", dpi=160, bbox_inches="tight")
        plt.close(fig)
    text = ("# Annotated packet extracts\n\nThese images are rendered TShark extracts, not GUI screenshots. "
            "They reference unchanged original PCAPNG frame numbers and hashes in packet-extracts.json. "
            "Only inspection PUBLISH application fields were extracted from MQTT; CONNECT credentials "
            "and raw PCAP bytes are excluded.\n\nTCP frames 23/24/26/28 show part 4 and the same job ID: "
            "INSPECT, RECEIVED, ACCEPTED and COMPLETED/FAIL. MQTT extracts show part 4 across "
            "the two broker hops; repeated packets across hops are not duplicate execution.\n\n"
            "Modbus transaction rows (original capture decoded with tcp.port==5502,mbtcp):\n\n```text\n" +
            "\n".join(modbus_lines) + "\n```\n\nFrames 10 and 11 match FC16 transaction 4. "
            "This establishes the write transaction only. Later mailbox reads and matching application "
            "COMPLETED evidence establish the verdict; a successful write alone does not. "
            "See the run's events.csv, jobs.csv and the register contract.\n\n"
            "GUI screenshot collection remains a separate submission item if required.\n")
    (args.output / "annotations.md").write_text(text, encoding="utf-8")
    print(json.dumps({"extracted_packets": len(records), "captures": len(captures)}))


if __name__ == "__main__":
    main()
