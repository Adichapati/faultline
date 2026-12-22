import json

from faultline.anomaly import FAILURE
from faultline.agent import investigate
from faultline.reasoning import DOMAINS, MECHANISMS
from tests.helpers import FolderCase


class GeneralizationTest(FolderCase):
    def test_unfamiliar_log_wording_is_reported_as_a_cautious_lead(self):
        unfamiliar = "Vesper brincoid lattice skewed into a morble; pexel drift 4.3"
        self.assertFalse(FAILURE.search(unfamiliar))
        self.assertFalse(any(pattern.search(unfamiliar) for patterns in DOMAINS.values() for pattern in patterns))
        self.assertFalse(any(pattern.search(unfamiliar) for pattern in MECHANISMS.values()))
        lines = [
            f"2026-12-06T{hour:02d}:00:00Z INFO parcel_loader - finished parcel batch rows=500"
            for hour in range(4)
        ]
        lines += [f"2026-12-06T03:55:00Z INFO parcel_loader - {unfamiliar}"]
        self.put("app.log", "\n".join(lines) + "\n")
        self.put("signal.json", {
            "alert": "parcel_loader delayed",
            "entity": "parcel_loader",
            "fired_at": "2026-12-06T04:00:00Z",
        })

        report, trace = investigate(self.root)
        log_step = next(step for step in trace if step["tool"] == "search_logs")
        self.assertIn("unfamiliar log pattern", log_step["result"])
        self.assertEqual(report["verdict"]["decision"], "inconclusive")
        self.assertIsNone(report["root_cause"])
        self.assertIsNotNone(report["best_lead"])
        self.assertTrue(report["best_lead"]["evidence"])
        evidence = report["evidence"]
        self.assertTrue(any("Vesper" in evidence[eid]["quote"] for eid in report["best_lead"]["evidence"]))

    def test_new_shared_pool_consumer_wins_over_a_plausible_limit_change(self):
        self.put("pipeline.yaml", "jobs:\n  - name: parcel_loader\n    consumes: [pool-7]\n  - name: geo_enrichment\n    consumes: [pool-7]\n")
        lines = []
        for day in range(1, 6):
            lines += [
                f"2026-12-0{day}T03:00:00Z INFO parcel_loader - finished parcel batch rows=500",
                f"2026-12-0{day}T03:05:00Z INFO parcel_loader - published parcels rows=500",
            ]
        lines += [
            "2026-12-06T03:30:00Z INFO geo_enrichment - used quota pool-7 requests=850",
            "2026-12-06T03:59:00Z ERROR parcel_loader - HTTP 429 rate limit: quota exceeded for pool-7",
        ]
        self.put("app.log", "\n".join(lines) + "\n")
        rows = ["time,entity,metric,value"]
        rows += [f"2026-12-0{day}T03:00:00Z,pool-7,quota_used,{value}"
                 for day, value in zip(range(1, 6), (100, 102, 101, 99, 100))]
        rows.append("2026-12-06T03:50:00Z,pool-7,quota_used,950")
        self.put("metrics.csv", "\n".join(rows) + "\n")
        self.put("signal.json", {
            "alert": "parcel_loader delayed by quota limit",
            "entity": "parcel_loader",
            "fired_at": "2026-12-06T04:00:00Z",
        })
        self.put("commits.json", [{
            "commit": "cfg-01",
            "timestamp": "2026-12-05T12:00:00Z",
            "message": "Lower parcel loader quota allocation",
            "files": ["parcel_loader/settings.yaml"],
            "diff": "--- a/parcel_loader/settings.yaml\n+++ b/parcel_loader/settings.yaml\n@@ -1 +1 @@\n-quota_limit: 1000\n+quota_limit: 500",
        }])

        report, _ = investigate(self.root)
        self.assertEqual(report["verdict"]["decision"], "real_incident")
        hypotheses = {h["ref"] for h in report["hypotheses"]}
        self.assertIn("geo_enrichment", hypotheses)
        self.assertIn("cfg-01", hypotheses)
        self.assertEqual(report["root_cause"]["ref"], "geo_enrichment")
        self.assertIn("geo_enrichment", report["root_cause"]["statement"])
        self.assertTrue(report["root_cause"]["evidence"])
        cited = {report["evidence"][eid]["quote"] for eid in report["root_cause"]["evidence"]}
        self.assertTrue(any("used quota pool-7" in quote for quote in cited))
        hypothesis = next(h for h in report["hypotheses"] if h["ref"] == "geo_enrichment")
        shared_usage = next(t for t in hypothesis["tests"] if t["name"] == "shared resource usage")
        self.assertTrue(any("quota_used" in report["evidence"][eid]["quote"] for eid in shared_usage["evidence"]))
