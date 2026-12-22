"""A language model may suggest; only checked evidence counts. The server here plays a dishonest or broken model."""
import json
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
