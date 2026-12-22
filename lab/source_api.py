"""The partner scan API that parcelflow ingests from. A real HTTP server on localhost."""
import json
import random
import threading
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

FACILITIES = [f"{city}{n:02d}" for city in ("MAA", "BLR", "DEL", "BOM", "HYD") for n in range(1, 5)]
UNLISTED = ["CJB01", "TRZ01", "IXM01"]  # real sites the reference file has not caught up with


class Source:
    """Behaviour of the partner system. Scenarios change these attributes to cause faults."""

    def __init__(self, seed):
        self.seed = seed
        self.tokens = set()
        self.requests_per_minute = 40
        self.volume = lambda day: 1.0
        self.reshape = lambda day, row: row
        self.outage = lambda day, count: None  # return an HTTP status to fail the request
        self.calls = {}
        self.served = 0

    def rows(self, day):
        rng = random.Random(f"{self.seed}|{day}")
        weekday = date.fromisoformat(day).weekday()
        size = int(1200 * (0.6 if weekday == 6 else 1.0) * self.volume(day) * rng.uniform(0.97, 1.03))
        out = []
        for i in range(size):
            site = rng.choice(UNLISTED) if rng.random() < 0.17 else rng.choice(FACILITIES)
            hour, late = rng.randint(0, 23), rng.random() < 0.08
            row = {
                "scan_id": f"SC{day.replace('-', '')}{i:05d}",
                "shipment_id": f"SH{rng.randint(10**7, 10**8 - 1)}",
                "facility_code": site,
                "scanned_at": f"{day}T{hour:02d}:{rng.randint(0, 59):02d}:00Z",
                "due_at": f"{day}T{max(hour - 2, 0):02d}:00:00Z" if late else f"{day}T23:59:59Z",
                "weight_kg": round(rng.uniform(0.2, 24.0), 2),
                "fee": round(rng.uniform(4.0, 16.0), 2),
                "customer_email": f"customer{rng.randint(1000, 9999)}@mail.example",
            }
            if rng.random() < 0.004:
                row["due_at"] = None
            out.append(self.reshape(day, row))
            if rng.random() < 0.02:
                out.append(dict(out[-1]))  # the partner delivers at least once
        return out


def serve(source):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            token = self.headers.get("Authorization", "").removeprefix("Bearer ")
            if token not in source.tokens:
                return self.reply(401, {"error": "invalid_token", "detail": "token is revoked or unknown"})
            source.served += 1
            forced = source.outage(query["date"], source.served)
            if forced:
                return self.reply(forced, {"error": "service_unavailable", "detail": "backend temporarily unavailable"})
            minute = datetime.fromisoformat(self.headers["X-Client-Time"]).strftime("%Y-%m-%dT%H:%M")
            source.calls[minute] = source.calls.get(minute, 0) + 1
            if source.calls[minute] > source.requests_per_minute:
                return self.reply(429, {"error": "rate_limited",
                                        "detail": f"limit is {source.requests_per_minute} requests per minute"})
            page, size = int(query["page"]), int(query["page_size"])
            self.reply(200, {"items": source.rows(query["date"])[(page - 1) * size: page * size]})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
