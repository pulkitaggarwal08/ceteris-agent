# ruff: noqa: E501
"""Preview the web version on this computer (ADR-045). Development only: never deploy this script.

    uv run python scripts/serve_hosted_preview.py            # the real AI, if a key is set
    uv run python scripts/serve_hosted_preview.py --fake     # a scripted AI that answers one known question

Answers on http://localhost:8790 (and 127.0.0.1), over plain http, with the Secure cookie flag off. With --fake,
the scripted AI expects one sample set; it is served at /dev-samples/ (either way) so the upload can be tried. That route exists only here.
"""

import argparse
import sys
import tempfile
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]


def samples() -> dict[str, bytes]:
    sys.path.insert(0, str(ROOT))
    from tests.web.test_walkthrough import _files

    return _files()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--port", type=int, default=8790)
    args = ap.parse_args()

    from ceteris.web.hosted import Hosted, HostedSettings

    provider = None
    files: dict[str, bytes] = {}
    if args.fake:
        sys.path.insert(0, str(ROOT))
        from ceteris.llm.fake import FakeProvider
        from tests.web.test_launch_log import _script

        provider = lambda: FakeProvider(_script())  # noqa: E731
    files = samples()
    root = Path(tempfile.gettempdir()) / "ceteris-hosted-preview"
    settings = HostedSettings(root=root, public_hosts=("localhost", "127.0.0.1"), https=False)
    site = Hosted(settings, provider_factory=provider)
    site.start_sweeper()

    async def app(scope, receive, send):
        path = scope.get("path", "")
        if (
            scope["type"] == "http" and path == "/dev-budget"
        ):  # what the AI has cost so far (this process)
            b = site.budget
            body = f'{{"calls_today": {b.calls_today}, "usd_today": {b.usd_today:.4f}}}'.encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"content-type", b"application/json")],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        if scope["type"] == "http" and files and path.startswith("/dev-samples/"):
            name = path.removeprefix("/dev-samples/")
            if name == "":
                body = "\n".join(files).encode()
            elif name in files:
                body = files[name]
            else:
                body = b""
            await send(
                {
                    "type": "http.response.start",
                    "status": 200 if body else 404,
                    "headers": [(b"content-type", b"text/plain; charset=utf-8")],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await site(scope, receive, send)

    print(
        f"Preview: http://localhost:{args.port}  ({'scripted AI' if args.fake else 'configured AI'}); data in {root}"
    )
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
