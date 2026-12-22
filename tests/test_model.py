"""A language model may suggest; only checked evidence counts. The server here plays a dishonest or broken model."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from faultline.agent import investigate
from faultline.model import Model
from tests.helpers import FolderCase
from tests import test_investigate


class ModelTest(FolderCase):
    def serve(self, reply):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(body)
                answer = reply(body) if callable(reply) else reply
                if isinstance(answer, int):  # a status code: the server refuses the request
                    self.send_response(answer)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                text = answer if isinstance(answer, str) else json.dumps(answer)
                data = json.dumps({"choices": [{"message": {"content": text}}],
                                   "usage": {"prompt_tokens": 100, "completion_tokens": 20}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return Model(url=f"http://127.0.0.1:{server.server_port}/v1", name="test-double"), requests

    def setUp(self):
        super().setUp()
        self.put("bundle.json", test_investigate.InvestigateTest.iam_incident(self))
        self.plain = investigate(self.root)[0]

    def scores(self, report):
        return {h["ref"]: h["score"] for h in report["hypotheses"]}

    def test_a_model_that_thinks_out_loud_still_answers(self):
        """Seen with qwen3:4b: unless told not to, it spends every token on thinking and the answer comes back empty."""
        good = {"opinions": [{"hypothesis": "H1", "explains": "no", "because": "x", "evidence": "E1", "quote": "orders_daily"}]}
        model, _ = self.serve(lambda body: good if body.get("reasoning_effort") == "none" else "")
        report, _ = investigate(self.root, model)
        self.assertNotEqual(self.scores(report), self.scores(self.plain))

    def test_a_server_that_does_not_know_the_thinking_setting_is_asked_without_it(self):
        good = {"searches": ["bucket"], "opinions": [{"hypothesis": "H1", "explains": "no", "because": "x", "evidence": "E1", "quote": "orders_daily"}]}
        model, requests = self.serve(lambda body: 400 if "reasoning_effort" in body else good)
        report, _ = investigate(self.root, model)
        self.assertNotEqual(self.scores(report), self.scores(self.plain))
        self.assertGreaterEqual(len(requests), 3)
        self.assertEqual(sum("reasoning_effort" in r for r in requests), 1, "it should remember, not try again every time")

    def test_an_invented_quote_is_rejected(self):
        model, _ = self.serve({"opinions": [{"hypothesis": "H2", "explains": "yes", "because": "x", "evidence": "E1",
                                             "quote": "the bucket update broke everything"}]})
        report, trace = investigate(self.root, model)
        self.assertEqual(self.scores(report), self.scores(self.plain))
        self.assertTrue(any("rejected" in s["result"] for s in trace if s["tool"] == "ask_model"))

    def test_a_supported_opinion_moves_the_score_by_a_limited_amount(self):
        def reply(body):
            return {"opinions": [{"hypothesis": "H1", "explains": "no", "because": "x", "evidence": "E1", "quote": "orders_daily"}]}
        model, _ = self.serve(reply)
        report, _ = investigate(self.root, model)
        self.assertAlmostEqual(self.scores(self.plain)["SetIamPolicy"] - self.scores(report)["SetIamPolicy"], 1.0)
        self.assertEqual(report["root_cause"]["ref"], "SetIamPolicy")

    def test_the_failure_itself_is_not_accepted_as_its_own_cause(self):
        """Seen with qwen3:4b: it named a warning about the failure as the cause, and the report became more sure of it."""
        bundle = test_investigate.InvestigateTest.iam_incident(self)
        bundle["logs"].append(test_investigate.entry("2026-12-06T03:00:09Z", "WARNING", "bigquery_resource", "retry 2 for orders_daily also denied"))
        self.put("bundle.json", bundle)
        plain = investigate(self.root)[0]

        def reply(body):
            found = re.search(r'id="(E\d+)"[^>]*>[^<]*retry 2 for orders_daily also denied', body["messages"][1]["content"])
            return {"searches": ["also denied"], "new_causes": [{"statement": "x", "evidence": found[1], "quote": "orders_daily also denied"}] if found else []}
        model, _ = self.serve(reply)
        report, trace = investigate(self.root, model)
        self.assertEqual(self.scores(report), self.scores(plain))
        self.assertTrue(any("about the failure itself" in s["result"] for s in trace if s["tool"] == "ask_model"))

    def test_agreement_does_not_make_the_report_more_sure_but_doubt_makes_it_less_sure(self):
        """Seen with qwen3:4b: it agreed with a wrong cause, and the confidence went up without any new evidence."""
        def say(**views):
            return {"opinions": [{"hypothesis": h, "explains": v, "because": "x", "evidence": "E1", "quote": "orders_daily"} for h, v in views.items()]}
        before = self.plain["root_cause"]["confidence"]
        agrees, _ = self.serve(say(H1="yes", H2="no", H3="no"))
        self.assertEqual(investigate(self.root, agrees)[0]["root_cause"]["confidence"], before)
        doubts, _ = self.serve(say(H1="no", H2="yes"))
        self.assertLess(investigate(self.root, doubts)[0]["root_cause"]["confidence"], before)

    def test_agreement_does_not_get_a_weak_cause_named(self):
        self.put("bundle.json", {
            "alert": {"name": "stock_levels job failed", "triggered_at": "2026-12-06T04:00:00Z", "entity": "stock_levels"},
            "logs": [test_investigate.entry("2026-12-06T03:00:04Z", "ERROR", "stock_levels", "job stopped with exit status 1")],
            "audit": [{"timestamp": "2026-12-01T11:00:00Z", "methodName": "UpdateBucket", "resourceName": "website-assets", "detail": "changed colour theme"}]})
        self.assertIsNone(investigate(self.root)[0]["root_cause"])
        model, _ = self.serve({"opinions": [{"hypothesis": h, "explains": "yes", "because": "x", "evidence": "E1", "quote": "stock_levels"} for h in ("H1", "H2")]})
        self.assertIsNone(investigate(self.root, model)[0]["root_cause"])

    def bakery(self, *extra):
        """A nightly job that breaks on the sixth night, with whatever log lines the test adds."""
        lines = [f"2026-12-0{d}T02:00:0{i}Z INFO oven_totals {t}" for d in range(1, 6) for i, t in enumerate(("opened tray list", "summed trays rows=310"))]
        self.put("bundle.json", {})
        self.put("jobs.log", "\n".join(sorted([*lines, "2026-12-06T02:00:00Z INFO oven_totals opened tray list", *extra,
                                                "2026-12-06T02:00:09Z ERROR oven_totals failed: tray list is locked by another session"])))
        self.put("alert.json", {"alert": "oven_totals failed", "job": "oven_totals", "fired_at": "2026-12-06T02:05:00Z"})

    def suggest(self, words):
        """Run with a model whose only idea is that the log line holding these words is the cause."""
        def reply(body):
            found = re.search(r'id="(E\d+)"[^>]*>[^<]*' + re.escape(words), body["messages"][1]["content"])
            return {"searches": [words], "new_causes": [{"statement": "x", "evidence": found[1], "quote": words}] if found else []}
        report, trace = investigate(self.root, self.serve(reply)[0])
        return report, " ".join(s["result"] for s in trace if s["tool"] == "ask_model")

    def test_an_everyday_log_line_is_not_accepted_as_a_cause(self):
        self.bakery()
        plain = investigate(self.root)[0]
        report, said = self.suggest("opened tray list")
        self.assertIn("happens regularly", said)
        self.assertEqual(report["root_cause"], plain["root_cause"])

    def test_a_warning_is_a_sign_of_trouble_and_not_its_cause(self):
        self.bakery("2026-12-06T02:00:05Z WARN oven_totals tray list busy, waiting for the other session")
        plain = investigate(self.root)[0]
        report, said = self.suggest("tray list busy, waiting")
        self.assertIn("about the failure itself", said)
        self.assertEqual(report["root_cause"], plain["root_cause"])

    def test_a_line_that_was_never_logged_before_can_be_suggested(self):
        self.bakery("2026-12-06T01:58:00Z INFO stock_count opened tray list for the yearly count, session kept")
        _, said = self.suggest("for the yearly count, session kept")
        self.assertRegex(said, "suggested cause added|not backed by a new piece")

    def test_agreement_with_a_weak_lead_does_not_settle_the_failure_domain(self):
        self.put("bundle.json", {})
        rows = [f"2026-12-0{d}T02:00:00Z,loaf_totals,row_count,{310 + d}" for d in range(1, 6)] + ["2026-12-06T02:00:00Z,loaf_totals,row_count,0"]
        self.put("metrics.csv", "\n".join(["time,entity,metric,value", *rows]))
        self.put("alert.json", {"alert": "loaf_totals is empty", "table": "loaf_totals", "fired_at": "2026-12-06T02:05:00Z"})
        plain = investigate(self.root)[0]
        self.assertIsNone(plain["root_cause"])
        quote = {"because": "x", "evidence": "E1", "quote": "loaf_totals"}
        model, _ = self.serve({"opinions": [{"hypothesis": "H1", "explains": "yes", **quote}]})
        self.assertEqual(investigate(self.root, model)[0]["failure_domain"], plain["failure_domain"])

    def test_the_same_opinion_repeated_counts_once(self):
        one = {"hypothesis": "H1", "explains": "no", "because": "x", "evidence": "E1", "quote": "orders_daily"}
        model, _ = self.serve({"opinions": [one] * 9, "searches": ["bigquery"]})
        report, _ = investigate(self.root, model)
        self.assertAlmostEqual(self.scores(self.plain)["SetIamPolicy"] - self.scores(report)["SetIamPolicy"], 1.0)

    def test_requested_searches_run_and_come_back_as_evidence(self):
        model, requests = self.serve(lambda body: {"searches": ["lifecycle rule"]})
        report, trace = investigate(self.root, model)
        self.assertTrue(any(s["tool"] == "search_text" and s["evidence"] for s in trace))
        self.assertIn("lifecycle", json.dumps(requests[1]))
        self.assertEqual(report["usage"]["model_calls"], len(requests))
        self.assertEqual(report["usage"]["tokens_in"], 100 * len(requests))

    def test_nonsense_or_a_dead_server_falls_back_to_the_rules(self):
        broken, _ = self.serve("I think it's fine!")
        dead = Model(url="http://127.0.0.1:9/v1", name="gone", timeout=2)
        for model in (broken, dead):
            report, _ = investigate(self.root, model)
            self.assertEqual(self.scores(report), self.scores(self.plain))
            self.assertIn("rules", report["usage"]["mode"])

    def test_the_model_never_sees_a_secret(self):
        bundle = test_investigate.InvestigateTest.iam_incident(self)
        bundle["logs"][-1]["textPayload"] += " password=hunter2pass"
        self.put("bundle.json", bundle)
        model, requests = self.serve({"searches": ["password"]})
        investigate(self.root, model)
        self.assertGreater(len(requests), 1)
        self.assertNotIn("hunter2pass", json.dumps(requests))
