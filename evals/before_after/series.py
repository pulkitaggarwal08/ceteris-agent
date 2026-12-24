# ruff: noqa: E501, SIM905
"""Series for testing the before-and-after check (ADR-058): simulated ones with a known truth, and real daily numbers
with fake launch dates. Development and held-out parts are split here, before anything was run."""

import json
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

CACHE = Path(__file__).resolve().parents[2] / "data" / "raw" / "before_after"
START, END = "2025-06-02", "2026-11-29"

NPM = """react vue express lodash axios typescript webpack eslint jest prettier chalk commander moment dayjs
uuid dotenv next vite rollup esbuild tailwindcss postcss sass redux zustand mobx rxjs socket.io mongoose sequelize
prisma knex pg mysql2 redis ioredis passport jsonwebtoken bcrypt cors helmet morgan winston pino mocha chai sinon
cypress playwright puppeteer cheerio marked yargs inquirer ora glob rimraf nodemon husky zod yup""".split()
WIKI = """Coffee Tea Bicycle Chess Piano Guitar Photography Gardening Origami Knitting Marathon Yoga Volcano
Earthquake Penguin Elephant Octopus Honey Chocolate Bread Cheese Pasta Sushi Pizza Algebra Calculus Geometry
Statistics Probability Philosophy Logic Economics Inflation Democracy Constitution Metre Kilogram Oxygen Carbon Iron
Gold Silver Copper Jupiter Saturn Mars Moon Galaxy Gravity Magnetism Electricity Battery Engine Bridge Canal
Lighthouse Library Museum Castle""".split()


def _get(url: str) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (urllib.parse.quote(url, safe="") + ".json")
    if not f.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "before-after-check/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            f.write_bytes(r.read())
    return json.loads(f.read_text())


def npm(name: str) -> np.ndarray:
    d = _get(f"https://api.npmjs.org/downloads/range/{START}:{END}/{name}")
    return np.array([p["downloads"] for p in d["downloads"]], dtype=float)


def wiki(title: str) -> np.ndarray:
    a, b = START.replace("-", ""), END.replace("-", "")
    d = _get("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/"
             f"{title}/daily/{a}/{b}")  # fmt: skip
    return np.array([p["views"] for p in d["items"]], dtype=float)


def real(part: str) -> list[tuple[str, np.ndarray]]:
    """part 'dev' = every other name from the first; 'held' = the rest."""
    k = 0 if part == "dev" else 1
    return [(f"npm {n}", npm(n)) for n in NPM[k::2]] + [(f"wiki {t}", wiki(t)) for t in WIKI[k::2]]


FAMILIES = ("independent", "ar50", "ar80", "growth", "counts", "season")


def simulated(family: str, rng: np.random.Generator, days: int) -> np.ndarray:
    """A daily number with a weekday pattern and no launch effect."""
    t = np.arange(days)
    week = np.array([1.05, 1.1, 1.1, 1.05, 0.95, 0.8, 0.85])[(t + rng.integers(7)) % 7]
    if family == "counts":
        return rng.poisson(12 * week).astype(float)
    rho = {"ar50": 0.5, "ar80": 0.8}.get(family, 0.0)
    e = np.zeros(days)
    z = rng.normal(0, 0.10, days)
    e[0] = z[0]
    for i in range(1, days):
        e[i] = rho * e[i - 1] + z[i] * (1 - rho**2) ** 0.5
    log = np.log(500) + np.log(week) + e
    if family == "growth":
        log = log + np.log(1.06) / 7 * t * rng.uniform(0, 1)  # up to 6% a week
    if family == "season":
        log = log + 0.15 * np.sin(2 * np.pi * (t / 365 + rng.uniform()))
    return np.exp(log)
