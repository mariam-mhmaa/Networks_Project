# Joint integration recording kit

All cases start NOT RUN. Directory creation is not a passed test. Copy this kit to a new attempt directory; never overwrite a previous attempt. Populate current COM/IP/image/boot details and keep credentials in the named environment variables only. Use docs/inspection-integration-checklist.md for launcher and procedures.

Keep original captures under each Jxx/captures directory and reviewed screenshots separately. Keep gateway/application logs, B serial, A raw trace, command/job IDs and batch JSON linked from acceptance-record.csv. Use PASS, FAIL, BLOCKED or NOT RUN explicitly. J10 remains BLOCKED until isolated Wi-Fi interruption is possible. Mark it when reviewing the sheet.

Copy the SQLite database and A raw trace consistently into final-stopped-session only after a clean stop. Preserve failures and uncertainty. Never clear the database to recover.

Independent preflight: verify host tools/dependencies, MQTT configuration/ACL examples, free storage, evidence checksums and checklist mapping. A-dependent work: its image/COM/mode, A native launcher ownership, physical batches, operator lease and mode-switch validation.
