"""A local page for the owner to label the T11 set, one paragraph at a time, into labels.csv.

    uv run python -m evals.rollout.label_server     # then open http://127.0.0.1:8766

It shows only the text, its source link and the guide's categories. It never shows a suggestion,
so the labels stay the owner's own (LABELLING.md). Each save rewrites labels.csv; `id` and `text`
are never changed. Standard library only; binds to 127.0.0.1.
"""

import csv
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
LABELS = HERE / "labels.csv"
ITEMS = HERE / "items.jsonl"
FIELDS = ["id", "text", "assignment_type", "drivers", "confidence", "notes"]
TYPES = {"randomized", "opt_in", "targeted", "staggered", "unknown", ""}
PORT = 8766


def read_rows() -> list[dict]:
    with LABELS.open(newline="") as f:
        return list(csv.DictReader(f))


def write_rows(rows: list[dict]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS)
    w.writeheader()
    w.writerows({k: r.get(k, "") for k in FIELDS} for r in rows)
    tmp = LABELS.with_suffix(".csv.part")
    tmp.write_text(buf.getvalue())
    tmp.replace(LABELS)  # atomic: a crash never leaves a half-written sheet


def payload() -> dict:
    sources = {}
    for line in ITEMS.read_text().splitlines():
        it = json.loads(line)
        sources[it["id"]] = {"url": it["source_url"], "revision": it["revision"]}
    rows = read_rows()
    return {"rows": rows, "sources": sources}


def save(update: dict) -> dict:
    rows = read_rows()
    row = next((r for r in rows if r["id"] == update.get("id")), None)
    if row is None:
        raise ValueError("unknown id")
    kind = update.get("assignment_type", "")
    if kind not in TYPES:
        raise ValueError("bad assignment_type")
    drivers = ";".join(
        d.strip().lower().replace(" ", "_")
        for d in update.get("drivers", "").split(";")
        if d.strip()
    )
    if kind in ("randomized", "unknown", ""):
        drivers = ""  # the guide: drivers only for opt_in and targeted
    conf = update.get("confidence", "")
    if conf not in ("sure", "unsure", ""):
        raise ValueError("bad confidence")
    row.update(
        assignment_type=kind,
        drivers=drivers,
        confidence=conf,
        notes=" ".join(update.get("notes", "").split())[:500],
    )
    write_rows(rows)
    return row


PAGE = (HERE / "label_page.html").read_text()


class Handler(BaseHTTPRequestHandler):
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost")

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802 - http.server naming
        if not self._host_ok():
            return self._send(403, b"local only", "text/plain")
        if self.path == "/":
            return self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        if self.path == "/data":
            return self._send(200, json.dumps(payload()).encode(), "application/json")
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):  # noqa: N802
        if not self._host_ok() or self.headers.get("X-Label") != "1" or self.path != "/save":
            return self._send(403, b"refused", "text/plain")
        try:
            n = min(int(self.headers.get("Content-Length", "0")), 20_000)
            row = save(json.loads(self.rfile.read(n)))
        except (ValueError, json.JSONDecodeError) as e:
            return self._send(400, str(e).encode(), "text/plain")
        return self._send(200, json.dumps(row).encode(), "application/json")

    def log_message(self, *args):  # keep the terminal quiet
        pass


def main() -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Labelling page: http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
    srv.serve_forever()


if __name__ == "__main__":
    main()
