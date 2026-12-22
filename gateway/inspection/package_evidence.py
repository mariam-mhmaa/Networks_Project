"""Build an inspection-only share package and a separate sensitive raw backup.

Never includes PCAPNG, firmware, sdkconfig or credential files in the share ZIP.
Original captures and logs are copied byte-for-byte only to --private-backup.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

from .evaluate import summarize


def timed_runs():
    return [f"{profile}-{condition}-{index:02d}"
            for profile in ("tcp", "mqtt", "modbus") for condition in ("normal", "fault")
            for index in range(1, 4)]


def selected(name):
    return name != "tcp-fault-03"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(path, rows):
    if not rows:
        return
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def redact(text, source):
    text = text.replace(str(source), "<LOCAL_EVIDENCE>")
    # No raw packet bytes are processed here. Drop textual credential/SSID
    # assignments rather than substituting secrets into another output.
    return "\n".join("[REDACTED configuration line]" if re.search(
        r"(?i)(password|passwd|username|ssid|credential)\s*[:=]", line) else line
                     for line in text.splitlines()) + "\n"


def manifest(root):
    rows = [{"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size,
             "sha256": digest(path)} for path in sorted(root.rglob("*")) if path.is_file()]
    table(root / "SHA256-MANIFEST.csv", rows)


def build(args):
    source = args.source.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    args.private_backup.mkdir(parents=True, exist_ok=False)
    raw = args.private_backup / "originals"
    raw.mkdir()
    share = args.output / "inspection-evidence"
    share.mkdir()
    names = timed_runs() + ["tcp-fault-04"]
    reports, per_run, per_job, resources, provenance, recovery = [], [], [], [], [], []
    for name in names:
        run = source / name
        report = json.loads((run / "inspection.json").read_text(encoding="utf-8"))
        if report["requested_jobs"] != 8 or len(report["jobs"]) != 8:
            raise ValueError(f"unexpected timed workload: {name}")
        for job in report["jobs"]:
            result = job.get("result") or {}
            expected = "FAIL" if (job["part"] + report["settings"]["K"]) % report["settings"]["N"] == 0 else "PASS"
            if (job["outcome"] != "COMPLETED" or result.get("job_id") != job["job_id"] or
                    result.get("part_id") != job["part"] or result.get("verdict") != expected or
                    result.get("batch_id") != report["batch_id"]):
                raise ValueError(f"incorrect/mismatched timed result: {name} part {job['part']}")
            per_job.append({"run": name, "matched": selected(name), "profile": report["profile"],
                            "condition": "fault" if "-fault-" in name else "normal",
                            "job_id": job["job_id"], "part_id": job["part"],
                            "batch_id": result["batch_id"], "run_no": result["run_no"],
                            "verdict": result["verdict"], "outcome": job["outcome"],
                            "latency_ms": job["request_to_outcome_ns"] / 1e6})
            if "logical_recovery_ns" in job:
                recovery.append({"run": name, "profile": report["profile"],
                                 "job_id": job["job_id"], "logical_recovery_ms": job["logical_recovery_ns"] / 1e6})
        reports.append((name, report))
        per_run.append({"run": name, "matched": selected(name), "profile": report["profile"],
                        "condition": "fault" if "-fault-" in name else "normal", **summarize(report)})
        provenance.append({"run": name, "source_commit": report.get("gateway_commit"),
                           "worktree_dirty": report.get("gateway_worktree_dirty"),
                           "firmware_sha256": report.get("firmware_sha256"),
                           "inspection_json_sha256": digest(run / "inspection.json")})
        readings = re.findall(r"heap_free=(\d+) heap_min=(\d+) heap_largest=(\d+) inspection_stack_min_bytes=(\d+)",
                              (run / "b-serial.log").read_text(errors="replace"))
        resources.append({"run": name, "matched": selected(name), "profile": report["profile"],
                          "samples": len(readings), **{key: min(int(row[i]) for row in readings) if readings else None
                          for i, key in enumerate(("heap_free_min", "heap_watermark_min", "largest_block_min", "stack_free_min"))}})
    matched = sum(row["completed_jobs"] for row in per_run if row["matched"])
    total = sum(row["completed_jobs"] for row in per_run)
    if (matched, total) != (144, 152):
        raise ValueError("comparison counts differ from the documented baseline")
    table(share / "per-run.csv", per_run)
    table(share / "per-job.csv", per_job)
    table(share / "runtime-resources.csv", resources)
    table(share / "firmware-source-provenance.csv", provenance)
    table(share / "logical-recovery.csv", recovery)

    # Only known experiment directories are backed up, never the project root,
    # local broker directory, SDK config, firmware build trees, or credentials.
    directories = names + [f"{p}-commands-01" for p in ("tcp", "mqtt", "modbus")] + [
        "analysis-physical-selected-02", "analysis-physical-all-02"]
    for name in directories:
        shutil.copytree(source / name, raw / name)
        destination = share / "runs" / name
        destination.mkdir(parents=True)
        for path in sorted((source / name).iterdir()):
            if path.suffix.lower() not in {".json", ".csv", ".png", ".log"} or not path.is_file():
                continue
            target = destination / path.name
            if path.suffix.lower() in {".log"}:
                target.write_text(redact(path.read_text(errors="replace"), source), encoding="utf-8")
            else:
                shutil.copy2(path, target)
    for name in ("tcp-commands-01", "mqtt-commands-01", "modbus-commands-01"):
        with (source / name / "checks.csv").open(encoding="utf-8-sig", newline="") as stream:
            checks = list(csv.DictReader(stream))
        if len(checks) != 10 or any(row["passed"].lower() != "true" for row in checks):
            raise ValueError(f"configuration checks incomplete: {name}")

    if args.resilience and args.resilience.exists():
        shutil.copytree(args.resilience, args.private_backup / "resilience-originals")
        for path in sorted(args.resilience.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".json", ".jsonl", ".csv", ".log", ".md"}:
                target = share / "resilience" / path.relative_to(args.resilience)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(redact(path.read_text(errors="replace"), source), encoding="utf-8")
    docs = share / "docs"
    docs.mkdir()
    repo = Path(__file__).resolve().parents[2]
    for name in ("inspection-physical-results.md", "inspection-carriers.md", "inspection-experiment.md",
                 "inspection-verification.md", "inspection-integration-readiness.md",
                 "inspection-integration-checklist.md", "system-integration-handover.md",
                 "production-integration.md", "milestone2-requirements.md", "architecture.md",
                 "station-protocol.md", "operator-protocol.md", "contributions.md"):
        if (repo / "docs" / name).exists():
            shutil.copy2(repo / "docs" / name, docs / name)
    shutil.copy2(repo / "requirements.txt", share / "requirements.txt")
    examples = docs / "examples"
    examples.mkdir()
    for name in ("mosquitto-production.conf", "mosquitto-production.acl"):
        shutil.copy2(repo / "docs/examples" / name, examples / name)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 4))
    for index, profile in enumerate(("tcp", "mqtt", "modbus")):
        values = [row["logical_recovery_ms"] for row in recovery if row["profile"] == profile]
        ax.scatter([index] * len(values), values, label=f"{profile}: n={len(values)}")
    ax.set_xticks(range(3), ["TCP", "MQTT QoS 1", "Modbus TCP"])
    ax.set_ylabel("Logical interruption to matching completion (ms)")
    ax.set_title("Selected standalone fault runs; not physical Wi-Fi loss or reboot")
    ax.grid(axis="y", alpha=.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(share / "logical-recovery.png", dpi=160)
    plt.close(fig)
    if args.annotations and args.annotations.exists():
        shutil.copytree(args.annotations, share / "annotated-packets")
    if args.software and args.software.exists():
        (share / "software").mkdir()
        for path in args.software.iterdir():
            if path.is_file() and path.suffix in {".md", ".log", ".json"}:
                (share / "software" / path.name).write_text(
                    redact(path.read_text(errors="replace"), source), encoding="utf-8")
    (share / "README.md").write_text(
        "# Inspection evidence handover\n\n144 matched timed jobs / 18 runs; 152 timed jobs / 19 runs including "
        "tcp-fault-03, which missed its recovery criterion. Configuration and new resilience jobs are separate.\n\n"
        "Original evaluator CSV/JSON and PNG plots are copied; serial/capture/evaluator log text is redacted "
        "for configuration assignments and local evidence paths. No PCAPNG, BIN, SDK configuration or broker "
        "credential file is included. Packet screenshots/extracts are separately labelled.\n\n"
        "The private backup is separate and may contain plaintext MQTT credentials in captures. "
        "Do not share or upload that backup. Preserve it on access-controlled storage. "
        "This archive is not an encrypted backup. Review submission extracts before public release.\n\n"
        "Use docs/inspection-integration-readiness.md for current gates, limits and physical test status. "
        "Full A-gateway-B validation remains a joint task.\n", encoding="utf-8")
    manifest(args.private_backup)
    manifest(share)
    archive = args.output / "inspection-evidence-share.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(share.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(share.parent))
    (args.output / "inspection-evidence-share.sha256").write_text(digest(archive) + "  " + archive.name + "\n")
    print(json.dumps({"matched_jobs": matched, "all_timed_jobs": total,
                      "archive": str(archive), "archive_sha256": digest(archive),
                      "private_backup": str(args.private_backup)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--private-backup", type=Path, required=True)
    parser.add_argument("--resilience", type=Path)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--software", type=Path)
    build(parser.parse_args())


if __name__ == "__main__":
    main()
