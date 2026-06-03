"""
Zara CLI – entry point.

Commands:
  zara index                     Re-index entire vault
  zara ingest <file>             Ingest a file into vault
  zara extract <file>            Extract memories from file (print only)
  zara update-profile [section]  Update trusted profile sections
  zara update-style              Update writing-style profile
  zara search <query>            Keyword+vector hybrid search
  zara retrieve <query>          Search + graph expansion
  zara ask <question>            Ask Zara a question using memory
  zara graph                     Show vault graph statistics
  zara audit-log                 Show recent audit log entries
  zara tools list                List registered tools
  zara tools enable <name>       Enable a tool
  zara tools disable <name>      Disable a tool
"""
import json
import sys
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import print as rprint
from rich.markdown import Markdown

console = Console()


# ── Helpers ────────────────────────────────────────────────────────────────

def _pipeline():
    from zara.core.pipeline import get_pipeline
    return get_pipeline()


def _print_json(data):
    console.print_json(json.dumps(data, indent=2, default=str))


# ── CLI root ───────────────────────────────────────────────────────────────

@click.group()
def cli():
    """Zara – your personal AI memory agent."""
    pass


# ── zara index ────────────────────────────────────────────────────────────

@cli.command()
def index():
    """Re-index the entire vault (embeddings + FTS)."""
    with console.status("[bold green]Indexing vault...", spinner="dots"):
        result = _pipeline().index_vault()
    console.print(f"[green]✓[/green] Indexed [bold]{result['vector_indexed']}[/bold] notes into vector store + keyword index.")


# ── zara ingest ───────────────────────────────────────────────────────────

@cli.command()
@click.argument("file", type=click.Path(exists=True))
def ingest(file):
    """Ingest a file into the vault and extract memories."""
    with console.status(f"[bold green]Ingesting {file}...", spinner="dots"):
        result = _pipeline().process_file(Path(file))

    table = Table(title=f"Ingest result: {file}")
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="white")
    table.add_row("Memories extracted", str(result.get("memories_extracted", 0)))
    table.add_row("Notes saved",        str(result.get("notes_saved", 0)))
    console.print(table)


# ── zara extract ──────────────────────────────────────────────────────────

@cli.command()
@click.argument("file", type=click.Path(exists=True))
def extract(file):
    """Extract and print memories from a file (dry-run, no vault writes)."""
    from zara.core.extract import extract_from_file
    with console.status("[bold green]Extracting...", spinner="dots"):
        memories = extract_from_file(Path(file))

    if not memories:
        console.print("[yellow]No memories extracted.[/yellow]")
        return

    for i, m in enumerate(memories, 1):
        console.print(Panel(
            f"[bold]{m.type.value.upper()}[/bold]  confidence={m.confidence:.2f}\n"
            f"{m.text}\n"
            f"links={m.links}  tags={m.tags}",
            title=f"Memory {i}",
        ))


# ── zara update-profile ───────────────────────────────────────────────────

@cli.command("seed-profile")
@click.option("--force", is_flag=True, help="Overwrite existing profile files.")
def seed_profile(force):
    """Seed default profile files (about-me, preferences, projects, writing-style)."""
    from zara.core.seed import seed_profile as _seed
    written = _seed(force=force)
    if written:
        for name in written:
            console.print(f"[green]✓[/green] Seeded [bold]{name}[/bold]")
    else:
        console.print("[yellow]All profile files already exist. Use --force to overwrite.[/yellow]")


@cli.command("update-profile")
@click.argument("section", default="all")
def update_profile(section):
    """Update trusted profile (section: about-me, preferences, goals, current-projects, or 'all')."""
    from zara.core.profile import update_profile as _up
    with console.status(f"[bold green]Updating profile: {section}...", spinner="dots"):
        results = _up(section=section)
    for sec, path in results.items():
        console.print(f"[green]✓[/green] Updated [bold]{sec}[/bold] → {path}")


# ── zara update-style ─────────────────────────────────────────────────────

@cli.command("update-style")
def update_style():
    """Update writing-style profile from accumulated evidence."""
    from zara.core.profile import update_style as _us
    with console.status("[bold green]Updating writing style...", spinner="dots"):
        path = _us()
    console.print(f"[green]✓[/green] Writing style updated → {path}")


# ── zara search ───────────────────────────────────────────────────────────

@cli.command()
@click.argument("query")
@click.option("--top-k", default=5, show_default=True, help="Number of results")
def search(query, top_k):
    """Hybrid search across the vault."""
    with console.status("[bold green]Searching...", spinner="dots"):
        results = _pipeline().search(query, top_k=top_k)

    if not results:
        console.print("[yellow]No results found.[/yellow]")
        return

    table = Table(title=f"Search: {query!r}")
    table.add_column("#",     width=3)
    table.add_column("Score", width=6)
    table.add_column("Source", width=8)
    table.add_column("Note",  style="cyan")
    table.add_column("Excerpt")

    for i, r in enumerate(results, 1):
        table.add_row(
            str(i),
            f"{r['score']:.3f}",
            r.get("source", ""),
            r.get("note_title", ""),
            r.get("content", "")[:80].replace("\n", " "),
        )
    console.print(table)


# ── zara retrieve ─────────────────────────────────────────────────────────

@cli.command()
@click.argument("query")
@click.option("--top-k", default=5, show_default=True)
def retrieve(query, top_k):
    """Search + graph expansion – full retrieval pipeline."""
    with console.status("[bold green]Retrieving with graph expansion...", spinner="dots"):
        results = _pipeline().retrieve(query, top_k=top_k)

    if not results:
        console.print("[yellow]No results found.[/yellow]")
        return

    table = Table(title=f"Retrieve: {query!r}")
    table.add_column("#",      width=3)
    table.add_column("Score",  width=6)
    table.add_column("Source", width=8)
    table.add_column("Note",   style="cyan")
    table.add_column("Excerpt")

    for i, r in enumerate(results, 1):
        table.add_row(
            str(i),
            f"{r['score']:.3f}",
            r.get("source", ""),
            r.get("note_title", ""),
            r.get("content", "")[:80].replace("\n", " "),
        )
    console.print(table)


# ── zara ask ──────────────────────────────────────────────────────────────

@cli.command()
@click.argument("question")
def ask(question):
    """Ask Zara a question. She retrieves memory context first."""
    with console.status("[bold green]Thinking...", spinner="dots"):
        answer = _pipeline().ask(question)
    console.print(Panel(Markdown(answer), title="[bold blue]Zara[/bold blue]"))


# ── zara graph ────────────────────────────────────────────────────────────

@cli.command()
def graph():
    """Print vault graph statistics."""
    from zara.memory.graph import print_graph_summary
    summary = print_graph_summary()
    console.print(Panel(summary, title="[bold]Vault Graph[/bold]"))


# ── zara audit-log ────────────────────────────────────────────────────────

@cli.command("audit-log")
@click.option("--lines", default=50, show_default=True)
def audit_log(lines):
    """Show recent audit log entries."""
    from zara.tools.audit import read_log
    console.print(Markdown(read_log(lines=lines)))


# ── zara tools ────────────────────────────────────────────────────────────

@cli.group()
def tools():
    """Manage tool access."""
    pass


@tools.command("list")
def tools_list():
    """List all registered tools and their status."""
    import zara.tools.calendar  # ensure tools are registered
    from zara.tools.base import list_tools
    from zara.tools.permissions import is_enabled

    table = Table(title="Zara Tools")
    table.add_column("Name",        style="cyan")
    table.add_column("Access",      width=8)
    table.add_column("Enabled",     width=8)
    table.add_column("Description")

    for t in list_tools():
        enabled = "[green]yes[/green]" if is_enabled(t["name"]) else "[red]no[/red]"
        table.add_row(t["name"], t["access_level"], enabled, t["description"])

    console.print(table)


@tools.command("enable")
@click.argument("name")
def tools_enable(name):
    """Enable a tool by name."""
    from zara.tools.permissions import enable_tool
    enable_tool(name)
    console.print(f"[green]✓[/green] Enabled tool: [bold]{name}[/bold]")


@tools.command("disable")
@click.argument("name")
def tools_disable(name):
    """Disable a tool by name."""
    from zara.tools.permissions import disable_tool
    disable_tool(name)
    console.print(f"[yellow]✓[/yellow] Disabled tool: [bold]{name}[/bold]")


# ── Direct chat (no subcommand) ────────────────────────────────────────────

@cli.command("chat")
@click.argument("message")
@click.option("--source", default="chat", help="Source label for raw log")
def chat(message, source):
    """Send a message to Zara. She classifies, stores, and optionally answers."""
    with console.status("[bold green]Processing...", spinner="dots"):
        result = _pipeline().process_text(message, source=source)

    console.print(f"[dim]noise={result['is_noise']} | importance={result['importance_score']:.2f} | memories={result['memories_extracted']} | saved={result['notes_saved']}[/dim]")

    if not result["is_noise"]:
        with console.status("[bold green]Answering...", spinner="dots"):
            answer = _pipeline().ask(message)
        console.print(Panel(Markdown(answer), title="[bold blue]Zara[/bold blue]"))


if __name__ == "__main__":
    cli()
