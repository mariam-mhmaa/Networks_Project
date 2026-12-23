# Inspection evidence index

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
