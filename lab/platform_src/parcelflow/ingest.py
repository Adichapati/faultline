"""Pull one day of scan events from the partner API into the landing zone."""
import json
import urllib.error
import urllib.request


class SourceError(RuntimeError):
    pass


def read_secret(ctx, name, version):
    with open(ctx.secrets_file, encoding="utf-8") as fh:
        return json.load(fh)[name][str(version)]


def fetch_page(ctx, src, token, page):
    url = f"{ctx.source_url}/scans?date={ctx.run_date}&page={page}&page_size={src['page_size']}"
    request = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "X-Client-Time": ctx.clock.now.isoformat(),
    })
    attempt = 0
    while True:
        attempt += 1
        try:
            with urllib.request.urlopen(request, timeout=src["timeout_s"]) as resp:
                return json.load(resp)["items"]
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            ctx.log("WARN", "ingest_scans",
                    f"{src['name']} returned HTTP {exc.code} for page={page} attempt={attempt} body={body}")
            if exc.code in (401, 403):
                ctx.log("ERROR", "ingest_scans",
                        f"request rejected url={src['url']}/scans secret={src['secret']} "
                        f"secret_version={src['secret_version']} headers=Authorization: Bearer {token}")
                raise SourceError(f"{src['name']} rejected credentials: HTTP {exc.code}") from exc
            if attempt > src["max_retries"]:
                raise SourceError(f"{src['name']} still failing after {attempt} attempts: HTTP {exc.code}") from exc
            ctx.clock.sleep(src["backoff_s"] * attempt)
            request.headers["X-client-time"] = ctx.clock.now.isoformat()


def ingest_scans(ctx):
    src = ctx.config["source"]
    token = read_secret(ctx, src["secret"], src["secret_version"])
    out = ctx.ws / "landing/scans" / f"{ctx.run_date}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows, page = [], 1
    while True:
        items = fetch_page(ctx, src, token, page)
        ctx.log("INFO", "ingest_scans", f"fetched page={page} page_size={src['page_size']} rows={len(items)}")
        rows.extend(items)
        if len(items) < src["page_size"]:
            break
        page += 1
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    return f"wrote landing/scans/{ctx.run_date}.jsonl rows={len(rows)} pages={page}"
