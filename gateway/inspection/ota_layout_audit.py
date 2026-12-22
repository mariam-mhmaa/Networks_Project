"""Offline arithmetic check of a proposed OTA table, never flash/provisioning."""

import argparse
import csv
import json
from pathlib import Path


def audit(path, flash_bytes=4 * 1024 * 1024):
    rows = []
    with path.open(encoding="utf-8") as stream:
        for parts in csv.reader(line for line in stream if line.strip() and not line.lstrip().startswith("#")):
            name, kind, subtype, offset, size = [part.strip() for part in parts[:5]]
            offset, size = int(offset, 0), int(size, 0)
            if offset % (0x10000 if kind == "app" else 0x1000) or size <= 0 or size % 0x1000:
                raise ValueError("unaligned or empty partition: " + name)
            rows.append({"name": name, "type": kind, "subtype": subtype,
                         "offset": offset, "bytes": size, "exclusive_end": offset + size})
    ordered = sorted(rows, key=lambda row: row["offset"])
    end = 0x9000
    for row in ordered:
        if row["offset"] < end or row["exclusive_end"] > flash_bytes:
            raise ValueError("overlap or flash capacity exceeded: " + row["name"])
        end = row["exclusive_end"]
    ota = {row["subtype"]: row for row in rows if row["type"] == "app"}
    if not {"ota_0", "ota_1"}.issubset(ota) or not any(
            row["type"] == "data" and row["subtype"] == "ota" and row["bytes"] == 0x2000 for row in rows):
        raise ValueError("two OTA slots and two-sector otadata required")
    budget = min(ota[key]["bytes"] for key in ("ota_0", "ota_1"))
    images = {"B_TCP_measured": 805536, "B_MQTT_measured": 806816, "B_Modbus_measured": 806240,
              "A_conservative_bound_not_actual_size": 1048576}
    return {"scope": "offline design arithmetic; physical capacity and OTA images unverified",
            "flash_bytes": flash_bytes, "partitions": rows, "slot_bytes": budget,
            "growth_reserve_bytes_proposed": 65536,
            "images": [{"image": name, "bytes": size, "headroom_bytes": budget - size,
                        "fits_with_proposed_growth_reserve": size + 65536 <= budget}
                       for name, size in images.items()]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path)
    parser.add_argument("--flash-bytes", type=int, default=4 * 1024 * 1024)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.table, args.flash_bytes)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps({"slot_bytes": report["slot_bytes"], "flash_bytes": args.flash_bytes, "status": "DESIGN_LAYOUT_VALID"}))


if __name__ == "__main__":
    main()
