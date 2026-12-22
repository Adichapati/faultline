# Results

## How the test works

1. The agent is frozen with a git tag.
2. Fifteen new incidents and their answer keys are written and committed.
3. The frozen agent is run on them once. The result is saved in `docs/*_first_run.json` and never edited.
4. Only then are weaknesses fixed, in general ways, with new tests on examples that are not in any set.

The agent never sees the answer keys. They are kept outside the incident folders.

Some incidents come from running a real pipeline and breaking it. Others are written by hand in the style of platforms the lab does not run, such as Airflow, Kubernetes, BigQuery, Pub/Sub, Kafka, Spark and dbt. Each set mixes in harmless changes at the same time as the real cause. Some alerts are false alarms, and some incidents have too little evidence on purpose.

## First runs

| Blind set | Verdict | Domain | Root cause | Answers given at 70% confidence or more | Of those, scored wrong |
|---|---|---|---|---|---|
| 1 | 13/15 | 11/15 | 9/15 | 5 | 2 |
| 2 | 12/15 | 9/15 | 3/15 | 4 | 2 |
| 3 | 15/15 | 7/15 | 7/15 | 5 | 0 |
| 4 | 13/15 | 9/15 | 8/15 | 3 | 0 |
| 5 (final) | 14/15 | 14/15 | 9/15 | 7 | 3 |

Scoring is strict. The report must contain the exact detail in the answer key, such as the commit or the field.

## Every miss in the final set

| Incident | What went wrong |
|---|---|
| `fifth-hand-06-eta` | It found the right change (smaller machines) at 86%, but did not print its number, CHG0091. |
| `fifth-hand-09-docks` | It found the right change (a removed check) at 95%, but did not print its number, 812. |
| `fifth-hand-12-manifest` | It found the right deployment at 88%, but did not say that the image tag went from 41 to 42. |
| `fifth-hand-01-rollup` | It saw that the scheduled run never started. It missed that a manual backfill was holding the only slot. |
| `fifth-hand-07-geo` | It named the rate limit but not the new job that used up the shared quota. It said the cause was not shown. |
| `fifth-hand-10-rates` | It answered "inconclusive" for a false alarm. The monitor's time zone had been changed. |
| `fifth-hand-04-photos` | Root cause right, domain wrong: it said "API failure" for a Google Cloud Storage outage. |

The first three were counted as wrong. They are also the three answers above 70% that were scored wrong.

## What changed after the final run

Two things, neither of which changes how a cause is judged:

- The agent now prints a change's number and the text of a `change` column. This is a reporting fix of five lines in `faultline/evidence.py`.
- Reports no longer depend on the order in which Python happens to walk a set. Before this, one report of the 81 listed three pieces of evidence in a different order from run to run. Its conclusion was always the same.

The optional model also changed (see below), but it is off by default. With the reporting fix, the final set scores 14/15, 14/15 and 12/15, but **that is not a blind result**, so 9/15 stays as the headline.

## The optional model

We tested the agent with a real language model, `qwen3:4b`, running through Ollama on a laptop. These are not blind results, because we fixed problems between the runs.

| Run | Incidents | Root cause, rules only | Root cause, with model | What we saw |
|---|---|---|---|---|
| 1 | Final set | 12/15 | 12/15 | Confidence rose on 9 incidents, and in 2 of them the named cause was wrong. |
| 2 | Final set | 12/15 | 12/15 | One wrong answer still rose from 56% to 81%. |
| 2 | First set | 15/15 | **14/15** | The model suggested an ordinary log line as the cause. It also made one failure domain wrong. |
| 3 | Final set | 12/15 | 12/15 | One right answer became less sure, from 89% to 57%. |
| 3 | First set | 15/15 | 15/15 | Nothing changed. |

The 12/15 includes the reporting fix described above. Before run 1, the feature did not work at all: the model spent its whole reply on thinking and never answered. Our stand-in server had not shown that.

The runs led to these rules:

- Thinking is turned off, because an unfinished thought is not an answer.
- A model's agreement cannot raise confidence or get a weak cause named. Its doubt can lower confidence.
- A cause that it suggests cannot be a message about the failure, or a line that is logged regularly.

A larger model might do better. We have not tested one. Every row is in [model_runs.json](model_runs.json).

## Limits of this test

- The same author wrote the agent and the incidents, so the incidents may share the author's blind spots. Your incidents may be harder.
- Fifteen incidents is a small set. One incident is worth almost seven points.
- One answer key was widened after its run. In `third-hand-06-fuel` the key first asked for the error code 410. The agent later named the vendor's shutdown notice instead, which we accept as right. The recorded first run was not changed.
- For some incidents more than one failure domain is fair. Those keys list each accepted domain, and were written that way before the run.
- The total that `python run.py` prints covers all 81 incidents: these 75 and the 6 the agent was first built on. It has been improved on all but the last set, so that total shows only that nothing broke.
