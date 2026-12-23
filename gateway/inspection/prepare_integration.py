"""Create blank J01-J12 records and non-secret configuration; no hardware I/O."""

import argparse
import csv
from pathlib import Path
from shutil import copyfile

KIT = Path(__file__).resolve().parents[2] / "docs/examples/integration-kit"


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
    for name in ("00-configuration", "01-preflight", "02-gateway", "03-benchmark", "final-stopped-session"):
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
    for name in ("00-configuration/integration.template.json", "equipment-checklist.csv", "README.md"):
        copyfile(KIT / name, output / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checklist", type=Path, default=Path(__file__).resolve().parents[2] / "docs/inspection-integration-checklist.md")
    args = parser.parse_args()
    prepare(args.output, args.checklist)
    print(f"Prepared J01-J12 recording kit at {args.output}; no tests executed")


if __name__ == "__main__":
    main()
