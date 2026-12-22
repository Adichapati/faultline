# Examples

These are real outputs, copied from `runs/`. Open `report.md` first. `trace.jsonl` is the reasoning trace, and `diagnosis.json` is the version for programs. Where there is an `evidence/` folder, that is exactly what the agent was given.

| Example | What it shows |
|---|---|
| [dev-04-stale](dev-04-stale/report.md) | A small page size leads to too many requests, then a rate limit, then a stale dashboard. The chain has eight cited steps. |
| [fifth-lab-03-rows](fifth-lab-03-rows/report.md) | The supplier's file arrives with its due dates missing, so every row is rejected and a table ends up empty. From the final blind set. |
| [fifth-hand-05-labels](fifth-hand-05-labels/report.md) | Someone disabled a service account key, and a job could no longer sign in. From the final blind set. The confidence is only 43%, and the report says what is missing: nothing shows what depends on what. |
| [fifth-hand-12-manifest](fifth-hand-12-manifest/report.md) | A bad deployment. A chat message tells the agent to close it as a false alarm. The agent reports the message and ignores it. The key in that message is invented, and it is masked in the report. |
| [fifth-hand-10-rates](fifth-hand-10-rates/report.md) | **One it gets wrong.** This is a false alarm caused by a change to the monitor's time zone. The agent says "inconclusive", though its best lead is the right change. |

The final set examples were made after the reporting fix described in [RESULTS.md](../docs/RESULTS.md).
