import os
import sys
import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich import box

from atlas.coordinator.coordinator import WorkflowCoordinator
from atlas.research.ingest import ResearchIngester
from atlas.web.server import run_web_server

console = Console()

def get_book_dir(name: str) -> str:
    # Always resolve inside the project's books/ subfolder
    return os.path.abspath(os.path.join("books", name))

@click.group()
def main() -> None:
    """
    Atlas: The Autonomous AI Book Publishing OS.
    """
    pass

@main.command()
@click.argument("name")
def init(name: str) -> None:
    """Initialize a new book project."""
    book_dir = get_book_dir(name)
    os.makedirs(os.path.join(book_dir, "research"), exist_ok=True)
    os.makedirs(os.path.join(book_dir, "chapters"), exist_ok=True)
    os.makedirs(os.path.join(book_dir, "summaries"), exist_ok=True)
    os.makedirs(os.path.join(book_dir, "exports"), exist_ok=True)
    os.makedirs(os.path.join(book_dir, "vector_db"), exist_ok=True)
    
    # Write a default book config template (merged with configs/atlas_config.yaml at runtime)
    config_path = os.path.join(book_dir, "book.yaml")
    with open(config_path, "w", encoding="utf-8") as f:
        f.write(f"""# Atlas Book Configuration
title: "{name.replace('_', ' ')}"
author: "Atlas Publishing System"
# Scale outline/writing for commercial length (50k ≈ 150 pages, 100k ≈ 300 pages)
target_word_count: 50000
model:
  name: "qwen2.5:latest"
  base_url: "http://localhost:11434"
outline:
  hierarchical: true
""")
    
    console.print(Panel(
        f"[green]Successfully initialized book project: [bold]{name}[/bold][/green]\n"
        f"Path: [blue]{book_dir}[/blue]\n\n"
        f"1. Place reference materials inside `books/{name}/research/`\n"
        f"2. Run outline planner: `atlas outline {name} --topic \"Topic\" --desc \"Description\"`",
        title="Atlas Initializer",
        box=box.DOUBLE
    ))

@main.command()
@click.argument("name")
@click.option("--file", "-f", type=click.Path(exists=True), help="Path to single document to ingest.")
@click.option("--dir", "-d", type=click.Path(exists=True), help="Path to directory of files to ingest.")
def research(name: str, file: str | None, dir: str | None) -> None:
    """Ingest reference papers, texts, and websites into vector memory."""
    book_dir = get_book_dir(name)
    if not os.path.exists(book_dir):
        console.print(f"[red]Error: Project '{name}' does not exist. Initialize first with `atlas init`.[/red]")
        sys.exit(1)
        
    coordinator = WorkflowCoordinator(book_dir)
    ingester = ResearchIngester(coordinator.mem)
    
    if file:
        console.print(f"[*] Ingesting single document: [blue]{file}[/blue]...")
        chunks = ingester.ingest_file(file)
        console.print(f"[green]Completed. Loaded {chunks} text segments into vector knowledge base.[/green]")
    elif dir:
        console.print(f"[*] Scanning and ingesting directory: [blue]{dir}[/blue]...")
        chunks = ingester.ingest_directory(dir)
        console.print(f"[green]Completed. Loaded {chunks} text segments into vector knowledge base.[/green]")
    else:
        # Default to book's research directory
        default_research_dir = os.path.join(book_dir, "research")
        console.print(f"[*] Ingesting default book research directory: [blue]{default_research_dir}[/blue]...")
        chunks = ingester.ingest_directory(default_research_dir)
        console.print(f"[green]Completed. Loaded {chunks} text segments into vector knowledge base.[/green]")

@main.command()
@click.argument("name")
@click.option("--topic", "-t", required=True, help="Topic title of the book.")
@click.option("--desc", "-d", required=True, help="Short summary of goals / transform promises.")
def outline(name: str, topic: str, desc: str) -> None:
    """Generate audience demographics, Book Bible rules, and chapter outlines."""
    book_dir = get_book_dir(name)
    if not os.path.exists(book_dir):
        console.print(f"[red]Error: Project '{name}' does not exist.[/red]")
        sys.exit(1)
        
    coordinator = WorkflowCoordinator(book_dir)
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
            ) as progress:
        task = progress.add_task(description="Running target market profiling...", total=None)
        coordinator.run_market_research(topic, desc)
        
        progress.update(task, description="Synthesizing brand guide & outlining chapters...")
        coordinator.generate_outline()
        
    console.print(f"[green]Book Outline generated successfully![/green]")

@main.command()
@click.argument("name")
@click.option("--max-sections", "-m", default=1, type=int, help="Write up to N sections in this execution run.")
def write(name: str, max_sections: int) -> None:
    """Draft, review, edit, and proofread pending sections sequentially."""
    book_dir = get_book_dir(name)
    if not os.path.exists(book_dir):
        console.print(f"[red]Error: Project '{name}' does not exist.[/red]")
        sys.exit(1)
        
    coordinator = WorkflowCoordinator(book_dir)
    console.print(Panel(f"Running writer phase for [bold]{name}[/bold]. Single run mode (max {max_sections} sections).", title="Atlas Writer"))
    coordinator.run_writing_phase(autonomous=False, max_sections=max_sections)

@main.command()
@click.argument("name")
def continue_loop(name: str) -> None:
    """Run fully autonomously until the manuscript is complete."""
    book_dir = get_book_dir(name)
    if not os.path.exists(book_dir):
        console.print(f"[red]Error: Project '{name}' does not exist.[/red]")
        sys.exit(1)
        
    coordinator = WorkflowCoordinator(book_dir)
    console.print(Panel(f"Running fully autonomous write loop for [bold]{name}[/bold]. System writes and edits without stopping.", title="Atlas Autonomous Coordinator"))
    coordinator.run_writing_phase(autonomous=True)

@main.command()
@click.argument("name")
def export(name: str) -> None:
    """Compile manuscript and export Markdown, EPUB, Doc, and PDF files."""
    book_dir = get_book_dir(name)
    if not os.path.exists(book_dir):
        console.print(f"[red]Error: Project '{name}' does not exist.[/red]")
        sys.exit(1)
        
    coordinator = WorkflowCoordinator(book_dir)
    console.print("[*] Compiling formatting layouts...")
    coordinator.compile_exports()
    console.print("[green]Export phase finished successfully. Look inside the project's `exports/` folder.[/green]")

@main.command()
@click.argument("name")
def stats(name: str) -> None:
    """Display real-time manuscript metrics, quality scoring, and memory stats."""
    book_dir = get_book_dir(name)
    if not os.path.exists(book_dir):
        console.print(f"[red]Error: Project '{name}' does not exist.[/red]")
        sys.exit(1)
        
    coordinator = WorkflowCoordinator(book_dir)
    db = coordinator.mem.db
    
    title = db.get_metadata("book_title", name)
    stage = db.get_metadata("workflow_stage", "unknown")
    
    # Calculate word count
    sections = db.get_all_chapters()
    total_words = 0
    total_sections = 0
    completed_sections = 0
    total_score = 0.0
    scored_sections = 0
    
    for ch in sections:
        sec_list = db.get_sections_for_chapter(ch["id"])
        total_sections += len(sec_list)
        for s in sec_list:
            total_words += s.get("word_count", 0)
            if s.get("status") == "final":
                completed_sections += 1
            if s.get("quality_score"):
                total_score += s["quality_score"]
                scored_sections += 1

    avg_score = round(total_score / scored_sections, 2) if scored_sections > 0 else 0.0
    est_pages = int(total_words / 350)  # Standard average words per page
    
    # Display Stats
    table = Table(title=f"Atlas Publishing Status: {title}", box=box.ROUNDED)
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="magenta")
    
    table.add_row("Current Workflow Stage", stage.upper())
    table.add_row("Progress sections completed", f"{completed_sections} / {total_sections}")
    table.add_row("Total Word Count", f"{total_words:,} words")
    table.add_row("Estimated Book Pages", f"{est_pages} pages")
    table.add_row("Average Section Score", f"{avg_score} / 100")
    
    # SQLite Glossary and Citations
    table.add_row("Glossary Terms Indexed", f"{len(db.get_glossary())}")
    table.add_row("Citations Cited", f"{len(db.get_citations())}")
    
    console.print(table)

@main.command()
def doctor() -> None:
    """Diagnose environment connectivity, Ollama model availability, and paths."""
    from atlas.config import load_atlas_config

    console.print("[*] Performing system checks...")
    cfg = load_atlas_config()
    model_name = cfg.ollama.model_name
    base_url = cfg.ollama.base_url

    try:
        import httpx

        r = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=5.0)
        if r.status_code == 200:
            console.print(f"[green][✓] Ollama server is running at {base_url}.[/green]")
            models = [m["name"] for m in r.json().get("models", [])]
            if model_name in models or any(model_name in name for name in models):
                console.print(f"[green][✓] Configured model '{model_name}' is available.[/green]")
            else:
                console.print(
                    f"[yellow][!] Ollama running, but '{model_name}' not found. "
                    f"Current models: {models}[/yellow]"
                )
            console.print(
                f"[dim]    Streaming={cfg.ollama.prefer_streaming} "
                f"read_timeout={cfg.ollama.read_timeout}s "
                f"hierarchical_outline={cfg.outline.hierarchical}[/dim]"
            )
        else:
            console.print("[red][✗] Ollama server returned error status.[/red]")
    except Exception as e:
        console.print(f"[red][✗] Ollama server connection failed: {e}[/red]")
        console.print("[red]    Please ensure Ollama is installed and running (`ollama serve`).[/red]")

    from atlas.memory.vector_mem import CHROMA_AVAILABLE

    if CHROMA_AVAILABLE:
        console.print("[green][✓] ChromaDB is installed and available.[/green]")
    else:
        console.print(
            "[yellow][!] ChromaDB not installed. Using pure-Python SQLite fallback vector DB.[/yellow]"
        )

    console.print("[green][✓] System checks completed successfully.[/green]")


@main.command()
@click.option("--host", default="127.0.0.1", show_default=True, help="Bind host for the local dashboard.")
@click.option("--port", default=8000, show_default=True, type=int, help="Bind port for the local dashboard.")
def web(host: str, port: int) -> None:
    """Start the local Atlas web dashboard."""
    console.print(
        Panel(
            f"Open [bold]http://{host}:{port}[/bold] in your browser.\n"
            f"The dashboard can create books, launch the pipeline, and stream logs.",
            title="Atlas Web Dashboard",
            box=box.DOUBLE,
        )
    )
    run_web_server(host=host, port=port)

if __name__ == "__main__":
    main()
