"""Command-line entry point.

- `ceteris serve` runs the local web app (ADR-007).
- `ceteris ask` runs the whole pipeline in the terminal, stopping at each checkpoint (ADR-011).
- `ceteris templates` prints the use-case templates (ADR-020).
"""

import json
from pathlib import Path

import typer

from ceteris import __version__
from ceteris.paths import config_path, runs_dir

app = typer.Typer(no_args_is_help=True, help="Ceteris: causal answers that refuse when unsure.")


@app.callback()
def main() -> None:
    """Ceteris command group."""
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

    from ceteris.web.app import create_app

    if hosted:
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
        uvicorn.run(site, host=host, port=port, log_level="warning", proxy_headers=False)
        return
    if host != "127.0.0.1":
        raise typer.BadParameter("The local app only listens on 127.0.0.1; --host is for --hosted")

    what = f"workspace {workspace}" if workspace else "the simulated demo company"
    typer.echo(f"Ceteris is running at http://127.0.0.1:{port} on {what}  (Ctrl+C to stop)")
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

ROLLOUT_TYPES = ["randomized", "opt_in", "targeted", "staggered", "unknown"]


def _split(s: str) -> list[str]:
    return [x.strip() for x in s.split(",") if x.strip()]


class TerminalCheckpoints:
    """Shows each draft and lets the person accept or change it (ADR-001's human checkpoints)."""

    def __init__(self, columns: list[str], descriptions: dict[str, str] | None = None):
        self.columns = columns
        self.descriptions = descriptions or {}

    def _col(self, label: str, default: str = "") -> str:
        while True:
            v = typer.prompt(label, default=default or None)
            if v in self.columns:
                return v
            typer.secho(f"  '{v}' isn't a column. Columns: {', '.join(self.columns)}", fg="red")

    def question(self, draft, error, columns):
        from ceteris.schema import CausalQuestion

        typer.secho("\n1. Question", bold=True)
        if draft:
            q = draft.question
            typer.echo(f"  change:  {q.treatment}\n  outcome: {q.outcome}\n  effect:  {q.estimand}")
            typer.echo(f"  {draft.explanation}")
            for a in draft.ambiguities:
                typer.secho(f"  check: {a}", fg="yellow")
            if typer.confirm("  Use this?", default=True):
                return q
        else:
            typer.secho(f"  Gemini couldn't draft it ({error}). Enter it yourself.", fg="yellow")
        t = self._col("  Column for the change", draft.question.treatment if draft else "")
        y = self._col("  Column for the outcome", draft.question.outcome if draft else "")
        est = typer.prompt("  Effect for everyone (ATE) or for those who got it (ATT)?", "ATE")
        est = est.strip().upper() if est.strip().upper() in ("ATE", "ATT") else "ATE"
        return CausalQuestion(treatment=t, outcome=y, unit="row", estimand=est)

    def rollout(self, draft, error):
        from ceteris.schema import Evidence, RolloutStory

        typer.secho("\n2. How did people end up with it?", bold=True)
        if draft:
            s = draft.story
            typer.echo(f"  type: {s.assignment_type}   {draft.explanation}")
            for e in s.evidence:
                typer.echo(f'  "{e.quote}"  ({e.url_or_path})')
            # Show what each mapped column measures, so a proxy substitution is visible (D7):
            # in T15, "haven't bought in a while" was once mapped to `history` (past-year spend).
            for d in s.selection_on:
                if d in self.columns:
                    meaning = self.descriptions.get(d, "no description")
                    typer.secho(f"  decided by the column '{d}': {meaning}", fg="cyan")
                    typer.echo(
                        "    Is that really what decided who got it? If not, answer n below."
                    )
            for d in draft.missing_drivers:
                typer.secho(f"  '{d}' isn't a column: Ceteris will refuse.", fg="yellow")
            for a in draft.ambiguities:
                typer.secho(f"  check: {a}", fg="yellow")
            if typer.confirm("  Use this?", default=True):
                return s
        else:
            typer.secho(f"  No draft ({error}).", fg="yellow")
        kind = typer.prompt(f"  Rollout type ({'/'.join(ROLLOUT_TYPES)})", "unknown")
        if kind not in ROLLOUT_TYPES:
            kind = "unknown"
        ev = []
        if kind != "unknown":
            quote = typer.prompt("  Paste the line that shows it")
            ev = [Evidence(source="text", url_or_path="stated at the checkpoint", quote=quote)]
        drivers = []
        if kind in ("opt_in", "targeted"):
            drivers = _split(typer.prompt("  What decided who got it (comma-separated)", ""))
        return RolloutStory(assignment_type=kind, evidence=ev, selection_on=drivers)

    def covariates(self, proposed, roles, candidates):
        typer.secho("\n3. Which columns to adjust for", bold=True)
        if roles:
            for c, r in roles.roles.items():
                typer.echo(f"  {c:24s} {r:8s} {roles.reasons.get(c, '')[:70]}")
        typer.echo(f"  Proposed (measured before the change): {', '.join(proposed) or 'none'}")
        covs = proposed
        if not typer.confirm("  Use these?", default=True):
            covs = _split(typer.prompt("  Columns (comma-separated)", ""))
        if not covs:
            return [], False
        ok = typer.confirm(
            "  Was every one of them measured BEFORE the change (so it can't have affected them)?",
            default=False,
        )
        return covs, ok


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
    except MissingKeyError as e:
        raise typer.BadParameter(str(e)) from e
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
        AutoAccept() if yes else TerminalCheckpoints([str(c) for c in df.columns], descriptions)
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
    typer.echo("\n" + result.markdown)
    if out:
        out.write_text(result.markdown)
    tin, tout = trace.tokens
    typer.secho(
        f"Run {trace.run_id}: {trace.seconds:.0f} s, {tin + tout:,} tokens, "
        f"about ${trace.cost_usd:.4f}. Trace: {path}",
        dim=True,
    )
