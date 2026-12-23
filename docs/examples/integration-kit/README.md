# Joint integration recording kit

All cases start NOT RUN. Use `python -B -m gateway.inspection.prepare_integration --output <NEW_RUN_DIR>` to generate a fresh attempt tree. Populate live COM, IP, image and boot details. Pass private credentials in the named environment variables. See `docs/inspection-integration-checklist.md` for procedures and `docs/system-integration-preflight.md` for exact launch commands.

Keep original captures under each Jxx/captures directory and reviewed screenshots separately. Keep gateway/application logs, B serial, A raw trace, command/job IDs and batch JSON linked from acceptance-record.csv. Use PASS, FAIL, BLOCKED or NOT RUN explicitly. J10 remains BLOCKED until isolated Wi-Fi interruption is possible. Mark it when reviewing the sheet.

Copy the SQLite database and A raw trace consistently into final-stopped-session only after a clean stop. Preserve failures and uncertainty. Never clear the database to recover.

Use `01-preflight` for identities and readiness observations, `02-gateway` for the production database and logs, and `03-benchmark` for the short mode-transition pilot artifacts. Preserve the original standalone comparison results in their existing evidence directories.
