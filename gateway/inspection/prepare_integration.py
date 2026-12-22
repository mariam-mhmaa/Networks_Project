"""Create blank J01-J12 records and non-secret configuration; no hardware I/O."""

import argparse
import csv
import json
from pathlib import Path


def cases(checklist):
    rows = []
    for line in checklist.read_text(encoding="utf-8").splitlines():
        if line.startswith("| J"):
            values = [value.strip() for value in line.strip("|").split("|")]
            if len(values) != 4:
                raise ValueError("unexpected joint-checklist row")
            rows.append(dict(zip(("test_id", "procedure", "pass_criteria", "required_evidence"), values)))
    if [row["test_id"] for row in rows] != [f"J{i:02d}" for i in range(1, 13)]:
        raise ValueError("joint checklist must contain J01-J12 exactly once and in order")
    return rows


def prepare(output, checklist):
    tests = cases(checklist)
    output.mkdir(parents=True, exist_ok=False)
    for name in ("00-configuration", "01-preflight", "final-stopped-session"):
        (output / name).mkdir()
    records = []
    for test in tests:
        for name in ("captures", "serial", "application", "screenshots", "reports"):
            (output / test["test_id"] / name).mkdir(parents=True)
        records.append({**test, "attempt": "", "status": "NOT RUN", "tester": "", "start_utc": "",
                        "end_utc": "", "gateway_commit": "", "a_image_sha256": "", "b_image_sha256": "",
                        "a_boot_id": "", "b_boot_id": "", "batch_id": "", "actual_settings": "",
                        "observed_behavior": "", "evidence_paths": "", "unresolved_issues": ""})
    with (output / "acceptance-record.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    config = {"schema_version": 1, "status": "TEMPLATE_NOT_READY",
              "a": {"serial_port": None, "ip": None, "integrated_image_sha256": None, "mode": "production"},
              "b": {"serial_port_for_logging": None, "ip": None, "carrier": "tcp", "port": 5001,
                    "expected_image_sha256": "4a51c580077b3a424165769fa146cebcd014f38bb1ff4b4bf623776b1f8adfea"},
              "gateway": {"listen_ip": None, "http_port": 8080, "python": ".venv/Scripts/python.exe"},
              "operator_mqtt": {"host": None, "port": 1883,
                                "username_environment": "MCT431_OPERATOR_GATEWAY_USERNAME",
                                "password_environment": "MCT431_OPERATOR_GATEWAY_PASSWORD"},
              "benchmark": {"broker_host": None, "broker_port": 1884, "station_host": None},
              "capture": {"wifi_interface": None, "operator_mqtt_requires_redaction": True},
              "j01": {"batch_size": 6, "production_time_ms": 100, "inspection_time_ms": 250,
                       "N": 3, "K": -1, "queue_capacity": 1, "full_policy": "block"},
              "j02": {"batch_size": 6, "production_time_ms": 250, "inspection_time_ms": 100,
                       "N": 3, "K": -1, "queue_capacity": 1, "full_policy": "block"}}
    (output / "00-configuration/integration.template.json").write_text(json.dumps(config, indent=2) + "\n")
    equipment = [
        ("Gateway PC and pinned Python environment", "AVAILABLE; versions/checks to record"),
        ("Operator PC/browser on same LAN", "VERIFY at joint session"),
        ("ESP32 A integrated firmware and data cable", "WAITING FOR OTHER MEMBER"),
        ("ESP32 B validated TCP image and stable power", "Previously validated; recheck identity/readiness"),
        ("Distinct A data cable and B power/serial cable", "Label before connecting"),
        ("Wi-Fi hotspot", "Existing iPhone hotspot available"),
        ("AP capable of isolating only B", "UNAVAILABLE; J10 blocked"),
        ("Wireshark/TShark and capture driver", "Installed; desktop automation screenshot runtime blocked"),
        ("MSVC 2022 Build Tools and Windows SDK", "B fixtures passed; A launcher repair coordinated separately"),
        ("ESP-IDF and private image/config archive", "Design/build provenance; no reflash in preparation"),
        ("Production MQTT broker, ACL and private credentials", "Recreate/verify locally; do not put passwords in this kit"),
        ("Secure original-evidence backup and free storage", "Verify before joint tests"),
        ("Independent power/current measurement equipment", "BONUS dependency only; not required for mandatory batches")]
    with (output / "equipment-checklist.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("equipment", "known_status", "checked_by", "verified_utc", "notes"))
        writer.writerows((*row, "", "", "") for row in equipment)
    (output / "README.md").write_text(
        "# Joint integration recording kit\n\nAll cases start NOT RUN. Directory creation is not a passed test. "
        "Copy this kit to a new attempt directory; never overwrite a previous attempt. Populate current "
        "COM/IP/image/boot details and keep credentials in the named environment variables only. "
        "Use docs/inspection-integration-checklist.md for launcher and procedures.\n\n"
        "Keep original captures under each Jxx/captures directory and reviewed screenshots separately. "
        "Keep gateway/application logs, B serial, A raw trace, command/job IDs and batch JSON linked "
        "from acceptance-record.csv. Use PASS, FAIL, BLOCKED or NOT RUN explicitly. "
        "J10 remains BLOCKED until isolated Wi-Fi interruption is possible. Mark it when reviewing the sheet.\n\n"
        "Copy the SQLite database and A raw trace consistently into final-stopped-session only after "
        "a clean stop. Preserve failures and uncertainty. Never clear the database to recover.\n\n"
        "Independent preflight: verify host tools/dependencies, MQTT configuration/ACL examples, free "
        "storage, evidence checksums and checklist mapping. A-dependent work: its image/COM/mode, "
        "A native launcher ownership, physical batches, operator lease and mode-switch validation.\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checklist", type=Path, default=Path(__file__).resolve().parents[2] / "docs/inspection-integration-checklist.md")
    args = parser.parse_args()
    prepare(args.output, args.checklist)
    print(f"Prepared J01-J12 recording kit at {args.output}; no tests executed")


if __name__ == "__main__":
    main()
