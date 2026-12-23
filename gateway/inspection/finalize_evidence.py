"""Verify and extend a sanitized inspection package, without new experiments."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
from statistics import mean, stdev
import zipfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify(path, expected):
    actual = sha(path.read_bytes())
    if actual.lower() != expected.lower():
        raise ValueError("archive checksum mismatch")
    with zipfile.ZipFile(path) as bundle:
        names = bundle.namelist()
        if len(names) != len(set(names)) or bundle.testzip():
            raise ValueError("duplicate archive entry or CRC failure")
        for name in names:
            item = PurePosixPath(name)
            if item.is_absolute() or ".." in item.parts or "\\" in name or ":" in name:
                raise ValueError("unsafe archive path")
            if item.suffix.lower() in {".pcapng", ".pcap", ".bin", ".exe"} or any(
                    value in name.lower() for value in ("sdkconfig", "credentials.json", ".passwd")):
                raise ValueError("prohibited raw/sensitive file")
        prefix = "inspection-evidence/"
        manifest = list(csv.DictReader(io.StringIO(bundle.read(prefix + "SHA256-MANIFEST.csv").decode())))
        for item in manifest:
            data = bundle.read(prefix + item["path"])
            if sha(data) != item["sha256"] or len(data) != int(item["bytes"]):
                raise ValueError("manifest mismatch: " + item["path"])
        listed = {prefix + item["path"] for item in manifest} | {prefix + "SHA256-MANIFEST.csv"}
        if listed != {name for name in names if not name.endswith("/")}:
            raise ValueError("unindexed archive file")
        runs = list(csv.DictReader(io.StringIO(bundle.read(prefix + "per-run.csv").decode())))
        jobs = list(csv.DictReader(io.StringIO(bundle.read(prefix + "per-job.csv").decode())))
        if len(runs) != 19 or len(jobs) != 152 or sum(row["matched"] == "True" for row in jobs) != 144:
            raise ValueError("matched/all-attempt counting mismatch")
        aggregates = json.loads(bundle.read(prefix + "runs/analysis-physical-selected-02/aggregate.json"))["summary"]
        checks = []
        for profile in ("tcp", "mqtt", "modbus"):
            for condition in ("normal", "fault"):
                sample = sorted(float(row["latency_ms"]) for row in jobs if row["matched"] == "True"
                                and row["profile"] == profile and row["condition"] == condition)
                key = profile + "-" + condition
                stats = aggregates[key]["latency_ms"]
                rank = .95 * (len(sample) - 1)
                lower = int(rank)
                p95 = sample[lower] + (rank - lower) * (sample[min(lower + 1, len(sample) - 1)] - sample[lower])
                if len(sample) != 24 or any(abs(computed - stats[field]) > .001 for field, computed in
                                            (("mean", mean(sample)), ("p95", p95), ("stdev", stdev(sample)))):
                    raise ValueError("comparison statistics mismatch: " + key)
                checks.append({"group": key, "n": len(sample), "mean_ms": mean(sample),
                               "p95_ms": p95, "sample_sd_ms": stdev(sample)})
    return {"base_archive_sha256": actual, "manifest_files_verified": len(manifest),
            "matched_jobs": 144, "all_timed_jobs": 152, "timed_runs": 19, "comparison_checks": checks}


def finalize(args):
    report = verify(args.base, args.expected_sha256)
    args.output.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(args.base) as bundle:
        bundle.extractall(args.output)
    root = args.output / "inspection-evidence"
    (root / "SHA256-MANIFEST.csv").rename(root / "BASE-SHA256-MANIFEST.csv")
    repo = Path(__file__).resolve().parents[2]
    docs = root / "docs"
    for name in ("inspection-technical-chapter.md", "inspection-wifi-feasibility.md",
                 "bonus-1-sleep-design.md", "bonus-4-ota-design.md", "inspection-preparation-summary.md"):
        shutil.copy2(repo / "docs" / name, docs / name)
    shutil.copytree(repo / "docs/inspection-report", docs / "inspection-report")
    (docs / "inspection-evidence").mkdir(exist_ok=True)
    shutil.copy2(repo / "docs/inspection-evidence/gui-screenshot-plan.md", docs / "inspection-evidence/gui-screenshot-plan.md")
    shutil.copy2(repo / "docs/examples/ota-4mb-design.csv", docs / "examples/ota-4mb-design.csv")
    (root / "reference").mkdir(exist_ok=True)
    shutil.copy2(repo / "reference/Notes_261222_082208.pdf", root / "reference/Notes_261222_082208.pdf")
    # Keep relative TA-note links in docs portable within the archive.
    shutil.copytree(args.kit, root / "integration-kit")
    (root / "report").mkdir()
    shutil.copy2(args.chapter_pdf, root / "report/inspection-chapter.pdf")
    shutil.copy2(args.ota_audit, root / "report/ota-layout-audit.json")
    report.update({"gui_screenshots": "BLOCKED_RUNTIME; annotated TShark extracts are not GUI screenshots",
                   "wifi_loss": "BLOCKED_EQUIPMENT; only iPhone hotspot available",
                   "bonus_implementation": "NOT IMPLEMENTED; design only"})
    (root / "FINAL-VERIFICATION.json").write_text(json.dumps(report, indent=2) + "\n")
    index = """# Inspection evidence index

Paths below refer to the extracted share archive. The source archive's checksum
and internal manifest were verified before adding the final report material.
FINAL-VERIFICATION.json independently recomputes the six matched latency groups.
SHA256-MANIFEST.csv covers every final shared file; BASE-SHA256-MANIFEST.csv is
the historical base-package manifest, not a claim that later additions existed then.

| Evidence | Archive path | Meaning |
|---|---|---|
| Per-job and per-run observations | per-job.csv; per-run.csv | 144 matched / 152 all timed jobs; 18 matched / 19 all timed runs |
| Selected normal/fault comparison | runs/analysis-physical-selected-02/ | Tables, aggregate, latency/completion and overhead |
| Preserved extra TCP fault | runs/tcp-fault-03/; runs/analysis-physical-all-02/ | Completed jobs but failed recovery criterion retained |
| Configuration checks | runs/tcp-commands-01/; mqtt-commands-01/; modbus-commands-01/ | Ten checks each; separate from timed job count |
| Runtime resources and provenance | runtime-resources.csv; firmware-source-provenance.csv | Logged minima and acquisition commit/image hashes |
| Logical recovery | logical-recovery.csv; logical-recovery.png | Three selected samples/carrier, not Wi-Fi loss or reboot |
| Physical reboot | resilience/idle-reboot-02/; resilience/accepted-reboot-02/ | Passing B-only reset records, old-job uncertainty and fresh readiness |
| Failed/export attempts | resilience/idle-reboot-01/; resilience/accepted-reboot-01/ | Originals preserved with explicit notes |
| Packet annotations | annotated-packets/ | Actual TShark extracts and original frame/capture-hash references |
| Wireshark GUI views | docs/inspection-evidence/gui-screenshot-plan.md | BLOCKED runtime; exact remaining view/caption procedure |
| Technical chapter | report/inspection-chapter.pdf; docs/inspection-technical-chapter.md | Measured findings, limits, diagrams and printable chapter |
| Diagrams and plot/table assets | docs/inspection-report/ | Five reproducible SVG diagrams and unchanged measurement plots |
| Joint integration kit | integration-kit/ | Non-secret config, equipment checklist, evidence tree, blank J01-J12 sheet |
| Wi-Fi feasibility | docs/inspection-wifi-feasibility.md | Equipment limitation and proposed actual disassociation tests |
| Bonus designs and TA notes | docs/bonus-1-sleep-design.md; docs/bonus-4-ota-design.md; reference/Notes_261222_082208.pdf | Design only, not implemented or physically validated |
| OTA arithmetic | report/ota-layout-audit.json; docs/examples/ota-4mb-design.csv | Offline 4 MiB proposal; not selected firmware configuration |

Raw PCAPNG, firmware BINs, sdkconfig and credentials are excluded. Original
captures/logs remain in the separate access-controlled private backup.
Text log copies are redacted; CSV/JSON and selected plots retain original data.
Do not count configuration, reboot or blank acceptance rows as campaign jobs.
Full A-gateway-B integration and both bonus demonstrations remain unperformed.
"""
    (root / "EVIDENCE-INDEX.md").write_text(index, encoding="utf-8")
    (docs / "inspection-evidence/EVIDENCE-INDEX.md").write_text(index, encoding="utf-8")
    secrets = []
    if args.credential_file:
        secret_data = json.loads(args.credential_file.read_text(encoding="utf-8-sig"))
        secrets = [value.encode() for value in secret_data.values() if isinstance(value, str) and len(value) >= 6]
    entries = []
    for path in sorted(root.rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            if any(secret in data for secret in secrets):
                raise ValueError("known broker credential found in shared material")
            entries.append({"path": path.relative_to(root).as_posix(), "bytes": len(data), "sha256": sha(data)})
    with (root / "SHA256-MANIFEST.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=("path", "bytes", "sha256"))
        writer.writeheader()
        writer.writerows(entries)
    archive = args.output / "inspection-evidence-share.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(root.rglob("*")):
            bundle.write(path, path.relative_to(args.output))
    checksum = sha(archive.read_bytes())
    (args.output / "inspection-evidence-share.sha256").write_text(checksum + "  " + archive.name + "\n")
    # Verify the actual final archive again, including all added files.
    verify(archive, checksum)
    print(json.dumps({"archive": str(archive), "sha256": checksum, "files": len(entries),
                      "known_credentials_checked": bool(secrets), "status": "VERIFIED_WITH_EXPLICIT_GAPS"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chapter-pdf", type=Path, required=True)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--ota-audit", type=Path, required=True)
    parser.add_argument("--credential-file", type=Path)
    finalize(parser.parse_args())


if __name__ == "__main__":
    main()
