"""Command-line entry point.

- `ceteris serve` runs the local web app (ADR-007).
- `ceteris ask` runs the whole pipeline in the terminal, stopping at each checkpoint (ADR-011).
- `ceteris templates` prints the use-case templates (ADR-020).
"""

import json
from pathlib import Path

import typer

from ceteris import __version__
from ceteris.paths import config_path, runs_dir, tilde
from ceteris.paths import home as home_dir

app = typer.Typer(no_args_is_help=True, help="Ceteris: causal answers that refuse when unsure.")


@app.callback()
def main() -> None:
    """Ceteris command group."""
    import os
    import shutil
    import sys

    # ADR-056: joblib (used by the flexible-model check) runs `sysctl` to count CPU cores on a Mac
    # and prints a long traceback when it can't find it. It lives in /usr/sbin on every Mac, which
    # some shells leave off PATH, so add it back.
    if sys.platform == "darwin" and shutil.which("sysctl") is None:
        os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + "/usr/sbin"

    from ceteris import redact

    redact.configure(config_path())  # P5.2 (ADR-040)


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(__version__)


@app.command()
def doctor(
    no_model: bool = typer.Option(False, "--no-model", help="Skip the one small model call"),
) -> None:
    """Check this machine: Python, settings, keys (never printed), a model call, write access."""
    from ceteris.doctor import report, run_checks

    text, ok = report(run_checks(model_call=not no_model))
    typer.echo(text)
    raise typer.Exit(0 if ok else 1)


@app.command()
def serve(
    port: int = 8765,
    workspace: Path | None = typer.Option(
        None, exists=True, file_okay=False, help="Your workspace (see `ceteris init`)"
    ),
    hosted: bool = typer.Option(
        False, help="The web version for visitors (ADR-045); needs CETERIS_HOSTED_HOSTS"
    ),
    host: str = typer.Option("127.0.0.1", help="With --hosted only: the address to listen on"),
) -> None:
    """Run the local web app at http://127.0.0.1:PORT (this machine only)."""
    import uvicorn

    if hosted:  # before the local app is imported: that loads pandas and scikit-learn (ADR-059)
        from ceteris.web.hosted import Hosted, HostedSettings

        if workspace is not None:
            raise typer.BadParameter("--hosted serves visitors' own uploads; drop --workspace")
        try:
            settings = HostedSettings.from_env()
        except ValueError as e:
            raise typer.BadParameter(str(e)) from e
        typer.echo(f"Ceteris web version on {host}:{port} for {', '.join(settings.public_hosts)}")
        typer.echo(f"Visitor data: {settings.root / 'sessions'} (emptied now, swept each minute)")
        site = Hosted(settings)
        site.start_sweeper()
        site.checker.watched = True
        site.checker.warm()
        # A visitor who never finishes an upload can't hold up a restart for longer than this.
        uvicorn.run(site, host=host, port=port, log_level="warning", proxy_headers=False,
                    timeout_graceful_shutdown=20)  # fmt: skip
        return
    if host != "127.0.0.1":
        raise typer.BadParameter("The local app only listens on 127.0.0.1; --host is for --hosted")

    from ceteris.web.app import create_app

    what = f"workspace {workspace}" if workspace else "the simulated demo company"
    typer.echo(f"Ceteris is running at http://127.0.0.1:{port} on {what}  (Ctrl+C to stop)")
    typer.echo(
        f"Check your own launch at http://127.0.0.1:{port}/check  (no key; your file stays here)"
    )
    app_ = create_app(trace_dir=runs_dir(), company_dir=workspace)
    uvicorn.run(app_, host="127.0.0.1", port=port, log_level="warning")


@app.command()
def templates(
    key: str = typer.Argument("", help="onboarding, pricing or campaign; all if empty"),
    example_out: Path | None = typer.Option(
        None, help="Write this template's example CSV (known true effect) to this path"
    ),
) -> None:
    """Print the use-case templates: unit, outcome, window, confounders, minimum columns, and
    the post-change columns that must not be adjusted for."""
    from ceteris import templates as tpl

    if key and key not in tpl.TEMPLATES:
        raise typer.BadParameter(f"choose one of {', '.join(tpl.TEMPLATES)}")
    if example_out is not None:
        if not key:
            raise typer.BadParameter("--example-out needs a template key")
        build, kind = tpl.EXAMPLES[key]
        df, truth = build()
        df.to_csv(example_out, index=False)
        typer.echo(f"Wrote {len(df):,} rows to {example_out} ({kind}). True effect: {truth:+.4f}")
        return
    for t in [tpl.TEMPLATES[key]] if key else tpl.TEMPLATES.values():
        typer.echo("\n".join(t.lines()) + "\n")


# ---------- ask ----------


def _split(s: str) -> list[str]:
    return [x.strip() for x in s.split(",") if x.strip()]


ROLLOUT_CHOICES = [
    ("randomized", "A random split: an A/B test, or a coin flip decided who got it"),
    ("opt_in", "People chose it themselves (they turned it on, or signed up for it)"),
    ("targeted", "Someone picked who got it (a platform, a country, a plan, a customer group)"),
    ("staggered", "It launched on a date for some groups; other groups never got it"),
    ("unknown", "I don't know"),
]
PLAIN_ROLLOUT = dict(ROLLOUT_CHOICES)
PLAIN_ESTIMAND = {
    "ATE": "the average effect across everyone",
    "ATT": "the effect on the people who got it",
}


def _wrap(text: str, indent: int = 2) -> str:
    import shutil
    import textwrap

    width = max(60, min(110, shutil.get_terminal_size((100, 20)).columns - 2))
    pad = " " * indent
    return textwrap.fill(
        " ".join(str(text).split()), width, initial_indent=pad, subsequent_indent=pad
    )


class TerminalCheckpoints:
    """Shows each draft and lets the person accept or change it (ADR-001's human checkpoints).

    Plain words throughout (ADR-056). With no AI key (`has_model=False`) nothing is drafted, so each
    step asks the person directly, using numbered menus instead of jargon.
    """

    def __init__(
        self,
        columns: list[str],
        descriptions: dict[str, str] | None = None,
        has_model: bool = True,
        notes: list[str] | None = None,
    ):
        self.columns = columns
        self.descriptions = descriptions or {}
        self.has_model = has_model
        self.notes = notes or []
        self.drivers: tuple[str, ...] = ()

    # ---------- small helpers ----------

    def progress(self, message: str) -> None:
        typer.secho(f"  {message}", dim=True)

    def _header(self, n: int, title: str) -> None:
        typer.secho(f"\nStep {n} of 3: {title}", bold=True)

    def _list(self, cols: list[str]) -> None:
        for i, c in enumerate(cols, 1):
            meaning = self.descriptions.get(c, "")
            typer.echo(f"   {i:>2}. {c}" + (f"  ({meaning})" if meaning else ""))

    def _resolve(self, token: str, cols: list[str]) -> str | None:
        t = token.strip()
        if t.isdigit() and 1 <= int(t) <= len(cols):
            return cols[int(t) - 1]
        return t if t in cols else None

    def _pick(self, label: str, cols: list[str], default: str = "") -> str:
        while True:
            v = typer.prompt(label, default=default or None)
            got = self._resolve(str(v), cols)
            if got:
                return got
            typer.secho(f"  '{v}' isn't one of the numbers or column names above.", fg="red")

    def _pick_many(self, label: str, cols: list[str], allow_other: bool = False) -> list[str]:
        """Numbers or names, comma-separated. Empty input means none. With `allow_other`, a name
        that isn't a column is kept (so Ceteris can say it isn't in the data, and refuse)."""
        while True:
            raw = typer.prompt(label, default="", show_default=False)
            out, bad = [], []
            for tok in _split(str(raw)):
                got = self._resolve(tok, cols)
                if got:
                    out.append(got)
                elif allow_other and not tok.isdigit():
                    out.append(tok)
                else:
                    bad.append(tok)
            if not bad:
                return list(dict.fromkeys(out))
            typer.secho(
                f"  Not recognised: {', '.join(bad)}. Use the numbers or names above.", fg="red"
            )

    # ---------- step 1 ----------

    def question(self, draft, error, columns):
        from ceteris.schema import CausalQuestion

        self._header(1, "What are you asking?")
        if draft:
            q = draft.question
            typer.echo(f"  The change:  {q.treatment}   (the column that says who got it)")
            typer.echo(f"  The result:  {q.outcome}   (what you hope the change moved)")
            typer.echo(f"  Measuring:   {PLAIN_ESTIMAND.get(q.estimand, q.estimand)}")
            for a in draft.ambiguities:
                typer.secho(_wrap(f"Check: {a}"), fg="yellow")
            if typer.confirm("  Is that right?", default=True):
                return q
            typer.echo("  Then pick them yourself:")
        elif self.has_model:
            typer.secho(
                "  The AI couldn't read the question this time, so pick the columns yourself:",
                fg="yellow",
            )
        else:
            typer.echo("  Pick the two columns from your file:")
        self._list(self.columns)
        t = self._pick(
            "  Which column says who got the change?",
            self.columns,
            draft.question.treatment if draft else "",
        )
        rest = [c for c in self.columns if c != t]
        y = self._pick(
            "  Which column is the result you care about?",
            self.columns,
            draft.question.outcome if draft else "",
        )
        while y == t:
            typer.secho("  That's the change column; pick the result.", fg="red")
            y = self._pick("  Which column is the result you care about?", rest)
        est = draft.question.estimand if draft else "ATE"
        # The unit's name from an ID column ("user_id" -> "user"), so the report says "3,240 users".
        ids = [c[:-3] for c in self.columns if c.lower().endswith("_id") and len(c) > 3]
        unit = draft.question.unit if draft else (ids[0] if len(ids) == 1 else "row")
        return CausalQuestion(treatment=t, outcome=y, unit=unit, estimand=est)

    # ---------- step 2 ----------

    def rollout(self, draft, error):
        from ceteris.schema import Evidence, RolloutStory

        self._header(2, "How did people end up with the change?")
        if draft:
            s = draft.story
            read = (
                "Your notes don't say how people were chosen."
                if s.assignment_type == "unknown"
                else f"From your notes: {PLAIN_ROLLOUT.get(s.assignment_type, s.assignment_type)}."
            )
            typer.echo(_wrap(read))
            for e in s.evidence:
                typer.echo(_wrap(f'"{e.quote}"  ({e.url_or_path})', 4))
            in_data = [d for d in s.selection_on if d in self.columns]
            if in_data:
                typer.secho(
                    _wrap(
                        f"What decided who got it: {', '.join(in_data)}. These are columns in your "
                        "file, so Ceteris can compare like with like."
                    ),
                    fg="cyan",
                )
                for (
                    d
                ) in in_data:  # D7: show what each mapped column measures, so a proxy is visible
                    if d in self.descriptions:
                        typer.echo(_wrap(f"{d} means: {self.descriptions[d]}", 4))
            for d in draft.missing_drivers:
                typer.secho(
                    _wrap(f"'{d}' decided it but isn't in your file, so Ceteris will refuse."),
                    fg="yellow",
                )
            for a in draft.ambiguities:
                typer.secho(_wrap(f"Check: {a}"), fg="yellow")
            if typer.confirm("  Is that right?", default=True):
                self.drivers = tuple(s.selection_on)
                return s
        elif self.has_model and self.notes:
            typer.secho(
                "  The AI couldn't read your notes this time, so answer it yourself:", fg="yellow"
            )
        elif self.notes:
            typer.echo(
                _wrap(
                    f"Without an AI key Ceteris can't read {', '.join(self.notes)}, "
                    "so answer from it:"
                )
            )
        for i, (_, label) in enumerate(ROLLOUT_CHOICES, 1):
            typer.echo(f"   {i}. {label}")
        n = 0
        while not 1 <= n <= len(ROLLOUT_CHOICES):
            v = str(typer.prompt("  Which one? (number)")).strip()
            n = int(v) if v.isdigit() else 0
        kind, label = ROLLOUT_CHOICES[n - 1]
        ev = []
        if kind != "unknown":
            quote = (
                typer.prompt(
                    "  Paste the sentence that says so (from the ticket or launch message), "
                    "or press Enter",
                    default="",
                    show_default=False,
                ).strip()
                or f"Stated by the person running Ceteris: {label}"
            )
            ev = [Evidence(source="text", url_or_path="stated at the checkpoint", quote=quote)]
        drivers: list[str] = []
        if kind in ("opt_in", "targeted"):
            typer.echo(
                _wrap(
                    "What decided who got it? Type the numbers of the columns (comma-separated). "
                    "If it was something your file doesn't have, type its name: Ceteris will "
                    "then say it can't answer fairly."
                )
            )
            self._list(self.columns)
            while True:
                drivers = self._pick_many("  What decided it", self.columns, allow_other=True)
                other = [d for d in drivers if d not in self.columns]
                if not other:
                    break
                typer.secho(
                    _wrap(
                        f"{', '.join(other)}: not a column in your file, so Ceteris will say it "
                        "can't compare fairly."
                    ),
                    fg="yellow",
                )
                if typer.confirm("  Keep it that way? (n to retype)", default=True):
                    break
        self.drivers = tuple(drivers)
        return RolloutStory(assignment_type=kind, evidence=ev, selection_on=drivers)

    # ---------- step 3 ----------

    def covariates(self, proposed, roles, candidates):
        self._header(3, "Which traits should be compared like with like?")
        typer.echo(
            _wrap(
                "Ceteris compares people who got the change with similar people who didn't. "
                "Use only traits already known BEFORE the change (signup week, platform, "
                "past visits), never something "
                "the change itself could have moved."
            )
        )
        auto = [d for d in self.drivers if d in candidates]
        if auto:
            typer.echo(
                _wrap(f"Always included, because they decided who got it: {', '.join(auto)}.")
            )
        if roles:
            plain = {
                "before": "known before the change",
                "after": "happens after the change: not used",
                "id": "an ID: not used",
            }
            for c in candidates:
                r = roles.roles.get(c, "")
                typer.echo(f"   {c:24s} {plain.get(r, r or 'unsure')}")
                if r not in ("before", "id") and roles.reasons.get(c):
                    typer.secho(_wrap(roles.reasons[c], 28), dim=True)
            typer.echo(f"  Suggested: {', '.join(proposed) or 'none'}")
            if typer.confirm("  Use the suggested ones?", default=True):
                covs = list(proposed)
            else:
                self._list(candidates)
                covs = self._pick_many(
                    "  Which ones? (numbers, comma-separated; Enter for none)", candidates
                )
        else:
            self._list(candidates)
            covs = self._pick_many(
                "  Which were known before the change? (numbers, comma-separated; Enter for none)",
                candidates,
            )
        covs = list(dict.fromkeys([*auto, *covs]))
        for attempt in (1, 2):
            if not covs:
                return [], False
            ok = typer.confirm(
                f"  Check: were all of these known before the change started ({', '.join(covs)})?",
                default=None,
            )
            if ok or attempt == 2:
                return covs, ok
            typer.echo(_wrap("Then pick again, leaving out anything measured after the change:"))
            self._list(candidates)
            picked = self._pick_many(
                "  Which were known before the change? (numbers, comma-separated; Enter for none)",
                candidates,
            )
            covs = list(dict.fromkeys([*auto, *picked]))


@app.command()
def init(
    out: Path = typer.Argument(..., help="New folder for the workspace"),
    csv: Path = typer.Option(..., exists=True, file_okay=False, help="Folder of CSV exports"),
    docs: Path | None = typer.Option(
        None, exists=True, file_okay=False, help="Folder of launch notes (.md, .txt)"
    ),
    flags: Path | None = typer.Option(None, exists=True, dir_okay=False, help="GrowthBook export"),
    dictionary: Path | None = typer.Option(
        None, exists=True, dir_okay=False, help='JSON: {"table.column": "meaning"}'
    ),
) -> None:
    """Build a workspace from your own exports, so the agent can work on your data (ADR-031)."""
    from ceteris.workspace import WorkspaceError, dictionary_template, init_workspace

    try:
        meta = init_workspace(out, csv, docs, flags, dictionary)
    except WorkspaceError as e:
        raise typer.BadParameter(str(e)) from e
    for t, m in meta["tables"].items():
        typer.echo(f"  {t}: {m['rows']:,} rows, {len(m['columns'])} columns (from {m['file']})")
    typer.echo(f"  documents: {meta['documents']}; flag export: {'yes' if meta['flags'] else 'no'}")
    if meta["columns_without_a_description"]:
        todo = out / "dictionary-to-fill.json"
        todo.write_text(json.dumps(dictionary_template(out), indent=2) + "\n")
        typer.echo(
            f"{meta['columns_without_a_description']} columns have no description. The agent reads "
            f"descriptions, not rows, so fill in {todo} and run:\n"
            f"  ceteris describe {out} --dictionary {todo}"
        )
    typer.echo(f"Then: ceteris serve --workspace {out}")


@app.command()
def describe(
    workspace: Path = typer.Argument(..., exists=True, file_okay=False),
    dictionary: Path = typer.Option(..., exists=True, dir_okay=False),
) -> None:
    """Store column meanings in a workspace."""
    from ceteris.workspace import set_dictionary

    n = set_dictionary(workspace, json.loads(dictionary.read_text()))
    typer.echo(f"Stored {n} column descriptions.")


@app.command()
def example(out: Path = typer.Argument(..., help="Folder to write example exports into")) -> None:
    """Write example exports (CSV files, notes, a flag file) from the simulated company."""
    import tempfile

    from ceteris.demo_company.enterprise import add_enterprise_sources
    from ceteris.demo_company.generate import DEV, build
    from ceteris.workspace import export_example

    with tempfile.TemporaryDirectory() as tmp:
        build(DEV, Path(tmp))
        add_enterprise_sources(DEV, Path(tmp))
        counts = export_example(Path(tmp), out)
    typer.echo(f"Wrote {len(counts)} CSV files, notes and flags to {out} (simulated data).")
    typer.echo(
        f"Try: ceteris init my-workspace --csv {out}/csv --docs {out}/notes "
        f"--flags {out}/flags.json --dictionary {out}/dictionary.json"
    )


@app.command("company")
def company_cmd(
    out: Path = typer.Option(..., help="Folder to write the simulated company into"),
    truths: Path | None = typer.Option(None, help="Where to save the planted truths (kept apart)"),
    enterprise: bool = typer.Option(
        True, help="Add tickets, Slack, wiki, dashboards and server logs (ADR-022)"
    ),
) -> None:
    """Build the simulated demo company (ADR-021): a database, a flag export and documents."""
    from ceteris.demo_company.enterprise import add_enterprise_sources
    from ceteris.demo_company.generate import DEV, build

    built = build(DEV, out)
    s = built.truths["sizes"]
    typer.echo(f"Built {out}: {s['users']:,} customers, {s['orders']:,} orders.")
    if enterprise:
        n = add_enterprise_sources(DEV, out)
        typer.echo(
            f"Added {n['tickets']} tickets, {n['slack_messages']} Slack messages, {n['docs']} "
            f"pages, {n['dashboards']} dashboards and {n['log_lines']:,} log lines."
        )
    if truths is not None:
        if truths.resolve().is_relative_to(out.resolve()):
            raise typer.BadParameter("keep the truths outside the company folder")
        truths.write_text(json.dumps(built.truths, indent=2) + "\n")


@app.command(hidden=True)
def agent(
    question: str = typer.Argument(..., help='e.g. "Did smart search increase orders?"'),
    company: Path = typer.Option(..., exists=True, file_okay=False, help="Company folder"),
    out: Path | None = typer.Option(None, help="Also write the report to this file"),
    trace_dir: Path = typer.Option(Path("ceteris-runs"), help="Where the run's JSON trace goes"),
) -> None:
    """Experimental agent mode: the agent investigates the company's data and documents itself.

    Hidden from --help for the public release (ADR-052): it scored 11-14 of 20 on unseen worlds.
    """
    from ceteris.agent.loop import run_agent
    from ceteris.agent.tools import Company
    from ceteris.config import load_config
    from ceteris.llm.settings import MissingKeyError, make_provider
    from ceteris.trace import Trace

    typer.echo(
        "Experimental: agent mode finds the launch itself and is often wrong on unfamiliar data "
        "(11-14 of 20 in testing). For a trustworthy answer use `ceteris ask` and give the "
        "launch date.",
        err=True,
    )
    cfg = load_config(config_path()).llm
    try:
        provider = make_provider(
            cfg.provider, cfg.model, fallback=cfg.fallback, fallback_model=cfg.fallback_model
        )
    except MissingKeyError as e:
        raise typer.BadParameter(str(e)) from e
    trace = Trace(cfg.input_usd_per_mtok, cfg.output_usd_per_mtok)

    def show(s) -> None:
        typer.echo(f"- {s.tool} ({s.seconds:.0f} s): {s.reason}\n    => {s.observation[:160]}")

    free_sql = load_config(config_path()).agent.free_sql
    res = run_agent(question, Company(company), provider, trace, on_step=show, free_sql=free_sql)
    typer.echo("")
    typer.echo(res.markdown)
    if out:
        out.write_text(res.markdown)
    path = trace.write(trace_dir)
    typer.echo(f"Trace: {path} (cost ${trace.cost_usd:.4f})")


# Sections kept for the report file only: useful to an analyst, noise on the first screen (ADR-056).
FILE_ONLY = (
    "What Ceteris did to your data",
    "How the rollout was established",
    "Is the data ready?",
    "What Ceteris could see",
)


def terminal_text(md: str) -> str:
    """The report for a terminal (ADR-056): the answer, plain words and checks, without markdown
    symbols or the technical detail after each check. Everything else stays in the report file."""
    import re

    out, skipping, skipped = [], False, []
    for line in md.splitlines():
        m = re.match(r"^(#+)\s+(.*)", line)
        if m and len(m.group(1)) == 2:
            skipping = m.group(2).strip() in FILE_ONLY
            if skipping:
                skipped.append(m.group(2).strip().rstrip("?"))
                continue
        if skipping:
            continue
        line = re.sub(r"\s*`[^`]*`\s*$", "", line)  # the check's technical detail
        line = line.replace("**", "").replace("`", "")
        if line.strip() and not m:  # wrap at word boundaries; list items keep a hanging indent
            hang = 2 if line.startswith("- ") else 0
            line = _wrap(line, 0).replace("\n", "\n" + " " * hang) if hang else _wrap(line, 0)
        if m:
            line = typer.style(
                m.group(2).upper() if len(m.group(1)) == 1 else m.group(2), bold=True
            )
        out.append(line)
    while out and not out[-1].strip():
        out.pop()
    if skipped:
        out += ["", f"The full report also covers: {'; '.join(skipped)}."]
    return "\n".join(out)


@app.command()
def tables(
    sqlite: Path = typer.Option(..., exists=True, dir_okay=False, help="SQLite database"),
) -> None:
    """List the tables and columns Ceteris can read (names only; no rows)."""
    from ceteris.connectors.sql import SQLiteSource

    for name, cols in SQLiteSource(sqlite).tables().items():
        typer.echo(f"{name}: {', '.join(cols)}")


@app.command()
def ask(
    question: str = typer.Argument(..., help='e.g. "Did the women\'s email increase visits?"'),
    data: Path | None = typer.Option(None, "--data", exists=True, dir_okay=False, help="CSV file"),
    sqlite: Path | None = typer.Option(
        None, exists=True, dir_okay=False, help="Read-only SQLite database (use with --query)"
    ),
    query: str = typer.Option("", help="One SELECT query that returns one row per unit"),
    flags: Path | None = typer.Option(
        None, exists=True, dir_okay=False, help="Exported GrowthBook features JSON (use --feature)"
    ),
    feature: str = typer.Option("", help="The flag key in --flags that shipped the change"),
    rollout: list[Path] = typer.Option(
        [], "--rollout", exists=True, dir_okay=False, help="Rollout notes (text or markdown)"
    ),
    github: str = typer.Option("", help="Up to 5 public GitHub PR, issue or release links"),
    columns: Path | None = typer.Option(
        None, exists=True, dir_okay=False, help='JSON data dictionary: {"column": "meaning"}'
    ),
    placebo: str | None = typer.Option(None, help="A number measured before the change"),
    baseline: str = typer.Option(
        "", help="Dated launch: the outcome measured before the launch (difference-in-differences)"
    ),
    pre_baseline: str = typer.Option(
        "", help="Dated launch: an earlier measurement, to check the groups moved alike before"
    ),
    template: str = typer.Option(
        "", help="Use-case template to check the data against (see `ceteris templates`)"
    ),
    drop_rows: bool = typer.Option(False, help="Drop rows with empty cells (reported)"),
    treated_value: str | None = typer.Option(
        None, help="Which value of the change column got the change, e.g. gate_40"
    ),
    yes: bool = typer.Option(False, "--yes", help="Accept every draft (labelled in the report)"),
    llm_report: bool = typer.Option(True, help="Let Gemini word the plain-English paragraph"),
    out: Path | None = typer.Option(None, help="Also write the report to this file"),
    trace_dir: Path = typer.Option(Path("ceteris-runs"), help="Where the run's JSON trace goes"),
) -> None:
    """Answer a causal question about a CSV, or refuse and say why."""
    import pandas as pd

    from ceteris.config import load_config
    from ceteris.connectors import SourceDoc
    from ceteris.connectors.github import GitHubError, fetch_github
    from ceteris.llm.settings import MissingKeyError, load_api_key, make_provider
    from ceteris.orchestrator import AskError, AskInputs, AutoAccept
    from ceteris.orchestrator import ask as run_ask
    from ceteris.templates import TEMPLATES
    from ceteris.trace import Trace

    if template and template not in TEMPLATES:
        raise typer.BadParameter(f"--template: choose one of {', '.join(TEMPLATES)}")
    cfg = load_config(config_path()).llm
    try:
        provider = make_provider(
            cfg.provider, cfg.model, fallback=cfg.fallback, fallback_model=cfg.fallback_model
        )
        has_model = True
    except MissingKeyError:
        # ADR-056: the key is optional. Without it nothing is drafted or sent; the person answers.
        from ceteris.llm.nokey import NoKeyProvider

        if yes:
            raise typer.BadParameter(
                "--yes accepts the AI's drafts, and no AI key is set. Run without --yes and answer "
                "the three questions yourself, or add GEMINI_API_KEY=... to "
                f"{tilde(home_dir() / '.env')}"
            ) from None
        provider, has_model, llm_report = NoKeyProvider(), False, False
        typer.secho(
            "No AI key found, so Ceteris will ask you three short questions instead of "
            "reading your "
            "notes. Nothing leaves this computer.",
            fg="cyan",
        )
    if (data is None) == (sqlite is None):
        raise typer.BadParameter("give either --data (a CSV) or --sqlite with --query")
    if sqlite is not None:
        from ceteris.connectors.sql import SqlError, SQLiteSource

        try:
            res = SQLiteSource(sqlite).run(query)
        except SqlError as e:
            raise typer.BadParameter(str(e)) from e
        df, data_name = res.df, f"a query on {res.source}: {res.sql}"
        typer.echo(f"Ran on {res.source} (read-only): {res.sql}\n{len(df):,} rows returned.")
    else:
        try:
            df = pd.read_csv(data)
        except Exception as e:  # noqa: BLE001
            raise typer.BadParameter(f"couldn't read {data} as CSV ({e})") from e
        data_name = data.name

    docs = [SourceDoc("text", "notes", p.name, p.name, p.read_text()) for p in rollout]
    if github:
        try:
            token = load_api_key("GITHUB_TOKEN")
        except MissingKeyError:
            token = None
        try:
            docs += fetch_github(github, token=token)
        except GitHubError as e:
            typer.secho(f"GitHub: {e} Continuing without it.", fg="yellow")
    descriptions = json.loads(columns.read_text()) if columns else None
    flag_draft = None
    if flags is not None:
        from ceteris.connectors.flags import FlagError, read_growthbook

        try:
            reading = read_growthbook(flags.read_text(), feature, [str(c) for c in df.columns])
        except FlagError as e:
            raise typer.BadParameter(str(e)) from e
        docs.append(reading.doc)
        flag_draft = reading.draft
        typer.echo(reading.draft.explanation)

    trace = Trace(cfg.input_usd_per_mtok, cfg.output_usd_per_mtok)
    checkpoints = (
        AutoAccept()
        if yes
        else TerminalCheckpoints(
            [str(c) for c in df.columns], descriptions, has_model, [p.name for p in rollout]
        )
    )
    inputs = AskInputs(
        question=question,
        df=df,
        notes=docs,
        descriptions=descriptions,
        placebo=placebo,
        missing="drop_rows" if drop_rows else "refuse",
        llm_report=llm_report,
        data_name=data_name,
        flag=flag_draft,
        baseline=baseline,
        pre_baseline=pre_baseline,
        template=template,
        treated_value=treated_value,
    )
    try:
        result = run_ask(inputs, provider, checkpoints, trace)
    except AskError as e:
        path = trace.write(trace_dir)
        typer.secho(f"Stopped: {e}\nTrace: {path}", fg="red", err=True)
        raise typer.Exit(1) from e
    path = trace.write(trace_dir)
    report_path = out or path.with_suffix(".md")
    report_path.write_text(result.markdown)
    typer.echo("\n" + terminal_text(result.markdown))
    typer.secho(f"\nFull report: {report_path}", bold=True)
    typer.secho(f"Record of every step (for checking later): {path}", dim=True)
