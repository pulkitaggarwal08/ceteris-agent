# The web version of Ceteris on Render's free plan (ADR-049). Render builds this from the GitHub repository.
# The Gemini key is entered in Render's own form (GEMINI_API_KEY); it is never in this image or the repository.
FROM python:3.12-slim

RUN pip install --no-cache-dir uv==0.10.10 && useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH UV_LINK_MODE=copy UV_NO_CACHE=1 UV_COMPILE_BYTECODE=1
WORKDIR /home/user/app

COPY --chown=user . .
RUN uv sync --frozen --no-dev
# Fetch the example datasets at build time, so a visitor never waits for a download.
RUN .venv/bin/python -c "from ceteris.web.demos import DEMOS; [d.load() for d in DEMOS]" \
    || echo "The examples will download on first use."
# Build the made-up shop now, so the server's start stays well under the free plan's 512 MB.
RUN .venv/bin/python -c "from ceteris.web.hosted import build_demo_template as b; from pathlib import Path; b(Path('/home/user/demo_company'))"
# Work out the answers to the check's examples now, so "Try an example" is instant even just after waking.
RUN .venv/bin/python -c "from ceteris.web.check_api import Checker; from pathlib import Path; Checker(quiet=True).prepare(Path('/home/user/examples.json'))"

# Free-plan settings (one thread for the maths: the plan has a tenth of a processor); each can be changed in Render's Environment tab without touching the code.
ENV CETERIS_HOSTED_HTTPS=true \
    CETERIS_HOSTED_TRUST_PROXY=true \
    CETERIS_HOSTED_CLIENT_IP_HEADER=true-client-ip \
    CETERIS_HOSTED_UPLOADS=false \
    CETERIS_HOSTED_ROOT=/tmp/ceteris-hosted \
    CETERIS_HOSTED_DEMO_TEMPLATE=/home/user/demo_company \
    CETERIS_HOSTED_EXAMPLES=/home/user/examples.json \
    CETERIS_HOSTED_QUESTIONS_PER_SESSION=6 \
    CETERIS_HOSTED_MAX_SESSIONS=30 \
    CETERIS_HOSTED_RUNS_AT_ONCE=1 \
    CETERIS_HOSTED_CALLS_PER_DAY=500 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1

# Render gives the address (RENDER_EXTERNAL_HOSTNAME) and the port (PORT) when the service starts.
CMD ["sh", "-c", "export CETERIS_HOSTED_HOSTS=\"${CETERIS_HOSTED_HOSTS:-$RENDER_EXTERNAL_HOSTNAME}\"; exec .venv/bin/ceteris serve --hosted --host 0.0.0.0 --port \"${PORT:-10000}\""]
