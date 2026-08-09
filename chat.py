#!/usr/bin/env python3
"""
Atlas Conversational CLI Dashboard (chat.py)
A gorgeous, live-updating publishing cockpit for Atlas Publishing OS.
"""

import os
import sys
import json
import httpx
import re
import logging
from typing import Dict, Any, List, Optional, Tuple
from rich.console import Console
from rich.panel import Panel
from rich.live import Live
from rich.spinner import Spinner
from rich.table import Table
from rich.layout import Layout
from rich import box
from rich.progress import Progress, BarColumn, TaskProgressColumn
from rich.text import Text

# Ensure project root is in python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atlas.coordinator.coordinator import WorkflowCoordinator

console = Console()

OLLAMA_URL = "http://localhost:11434"
CHAT_MODEL = "qwen2.5:latest"

# Setup custom logging handler to feed logs into the UI
class DashboardLogHandler(logging.Handler):
    def __init__(self, log_list: List[str]):
        super().__init__()
        self.log_list = log_list

    def emit(self, record):
        try:
            msg = self.format(record)
            # Remove any rich markdown tags from raw log formatting if they conflict
            self.log_list.append(msg)
            if len(self.log_list) > 12:
                self.log_list.pop(0)
        except Exception:
            self.handleError(record)


# Global log list for the dashboard
dashboard_logs: List[str] = []
log_handler = DashboardLogHandler(dashboard_logs)
log_handler.setFormatter(logging.Formatter("[dim]%(asctime)s[/dim] [cyan]»[/cyan] %(message)s", datefmt="%H:%M:%S"))

# Configure loggers
for logger_name in ("atlas", "atlas.coordinator", "atlas.models", "atlas.agents"):
    l = logging.getLogger(logger_name)
    l.setLevel(logging.INFO)
    l.addHandler(log_handler)
    # Prevent duplicate printing to stderr
    l.propagate = False


SYSTEM_PROMPT = """You are Atlas, the supportive and highly experienced Editor-in-Chief of the Atlas Publishing OS.
Your personality is encouraging, structured, practical, and highly collaborative. You speak like a senior book editor and writing coach.

You guide the user step-by-step. To execute any task, return a single JSON code block in your response matching one of these schemas:

1. Initialize a book:
```json
{
  "action": "init_book",
  "name": "PascalCaseBookName"
}
```

2. Configure overrides:
```json
{
  "action": "configure_book",
  "name": "PascalCaseBookName",
  "target_word_count": 50000,
  "min_chapters": 10,
  "score_threshold": 80.0
}
```

3. Scan and ingest research files:
```json
{
  "action": "run_research",
  "name": "PascalCaseBookName"
}
```

4. Generate outline & bible rules:
```json
{
  "action": "run_outline",
  "name": "PascalCaseBookName",
  "topic": "Book Topic",
  "desc": "Short description of target audience and goals"
}
```

5. Run autonomous writing loop:
```json
{
  "action": "run_writing_loop",
  "name": "PascalCaseBookName",
  "max_sections": 1
}
```

6. Export final formats (EPUB, DOCX, PDF):
```json
{
  "action": "run_export",
  "name": "PascalCaseBookName"
}
```

7. Get live stats:
```json
{
  "action": "get_stats",
  "name": "PascalCaseBookName"
}
```

Guidelines:
- Explain what you are doing before executing a command.
- Only run ONE action at a time.
- After an action completes, you will receive a SYSTEM message with the result. Use that result to continue the conversation.
- Suggest next steps (e.g. after outlining, suggest starting the writing loop).
"""


class AtlasChatCLI:
    def __init__(self):
        self.chat_history: List[Dict[str, str]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]
        self.client = httpx.Client(timeout=300.0)
        # Verify Ollama availability
        try:
            r = self.client.get(f"{OLLAMA_URL}/api/tags")
            if r.status_code != 200:
                raise RuntimeError("Ollama returned status error")
        except Exception as e:
            console.print(Panel(
                f"[red]Error: Cannot connect to Ollama server at {OLLAMA_URL}.[/red]\n"
                "Please make sure Ollama is installed and running (`ollama serve`).",
                title="Atlas Setup Failed",
                box=box.DOUBLE
            ))
            sys.exit(1)

    def speak(self, text: str) -> None:
        """Prints assistant response beautifully."""
        console.print(f"\n[bold green]Atlas Editor-in-Chief:[/bold green]")
        console.print(text.strip())

    def draw_dashboard(
        self,
        name: str,
        stage: str,
        current_item: str,
        completed_sections: int,
        total_sections: int,
        avg_score: float,
        word_count: int,
        spinner_label: str
    ) -> Layout:
        """Renders the beautiful publishing cockpit dashboard."""
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body")
        )
        layout["body"].split_row(
            Layout(name="progress_panel", ratio=1),
            Layout(name="log_panel", ratio=1)
        )

        # Header Title
        title_text = Text(f"Atlas Cockpit: '{name}' | Stage: {stage.upper()}", style="bold white on blue", justify="center")
        layout["header"].update(Panel(title_text, box=box.ROUNDED))

        # Left Panel: Progress and Stats
        progress_table = Table.grid(padding=1)
        progress_table.add_column(style="bold cyan", width=25)
        progress_table.add_column(style="magenta")

        progress_table.add_row("Current Task:", current_item)
        progress_table.add_row("Total Word Count:", f"{word_count:,} words")
        progress_table.add_row("Avg Quality Score:", f"{avg_score}%")
        progress_table.add_row("Completed Sections:", f"{completed_sections} / {total_sections}")

        # Add visual progress bar
        p_bar = Progress(BarColumn(bar_width=30), TaskProgressColumn())
        task_id = p_bar.add_task("progress", total=total_sections if total_sections > 0 else 1, completed=completed_sections)
        
        progress_content = Table.grid(padding=1)
        progress_content.add_row(progress_table)
        progress_content.add_row(p_bar)
        if spinner_label:
            progress_content.add_row(Spinner("dots", text=f"[yellow]{spinner_label}[/yellow]"))

        layout["progress_panel"].update(Panel(
            progress_content,
            title="Manuscript Build Progress",
            border_style="cyan",
            box=box.ROUNDED
        ))

        # Right Panel: Activity Log
        logs_text = "\n".join(dashboard_logs) if dashboard_logs else "[dim]Waiting for agent events...[/dim]"
        layout["log_panel"].update(Panel(
            logs_text,
            title="Live Agent Pipeline Stream",
            border_style="magenta",
            box=box.ROUNDED
        ))

        return layout

    def execute_action(self, action_dict: Dict[str, Any]) -> str:
        """Executes the corresponding local Atlas API command with live updates."""
        action = action_dict.get("action")
        name = action_dict.get("name")
        
        if not name:
            return "Error: Missing project 'name' parameter."

        book_dir = os.path.abspath(os.path.join("books", name))
        dashboard_logs.clear()

        if action == "init_book":
            # Live dashboard initialization
            dashboard = self.draw_dashboard(name, "init", "Initializing folders...", 0, 0, 0.0, 0, "Creating directories...")
            with Live(dashboard, refresh_per_second=4, transient=True) as live:
                try:
                    coordinator = WorkflowCoordinator(book_dir)
                    os.makedirs(os.path.join(book_dir, "research"), exist_ok=True)
                    os.makedirs(os.path.join(book_dir, "chapters"), exist_ok=True)
                    os.makedirs(os.path.join(book_dir, "summaries"), exist_ok=True)
                    os.makedirs(os.path.join(book_dir, "exports"), exist_ok=True)
                    os.makedirs(os.path.join(book_dir, "vector_db"), exist_ok=True)
                    
                    config_path = os.path.join(book_dir, "book.yaml")
                    if not os.path.exists(config_path):
                        with open(config_path, "w", encoding="utf-8") as f:
                            f.write(f"""# Atlas Book Configuration
title: "{name.replace('_', ' ')}"
author: "Atlas Publishing System"
target_word_count: 50000
model:
  name: "qwen2.5:latest"
  base_url: "http://localhost:11434"
outline:
  hierarchical: true
""")
                    dashboard_logs.append("[green]✓[/green] Folders created.")
                    dashboard_logs.append("[green]✓[/green] Default book.yaml template written.")
                    live.update(self.draw_dashboard(name, "init", "Complete", 1, 1, 0.0, 0, ""))
                    return f"Book '{name}' initialized successfully. Path: books/{name}."
                except Exception as e:
                    return f"Error initializing book: {e}"

        elif action == "configure_book":
            dashboard = self.draw_dashboard(name, "configure", "Updating configurations...", 0, 1, 0.0, 0, "Writing book.yaml overrides...")
            with Live(dashboard, refresh_per_second=4, transient=True) as live:
                try:
                    config_path = os.path.join(book_dir, "book.yaml")
                    if not os.path.exists(config_path):
                        return f"Error: Book '{name}' is not initialized yet. Run init first."
                    
                    target_words = action_dict.get("target_word_count", 50000)
                    min_chapters = action_dict.get("min_chapters", 10)
                    score_threshold = action_dict.get("score_threshold", 80.0)
                    
                    with open(config_path, "w", encoding="utf-8") as f:
                        f.write(f"""# Atlas Book Configuration
title: "{name.replace('_', ' ')}"
author: "Atlas Publishing System"
target_word_count: {target_words}
model:
  name: "qwen2.5:latest"
  base_url: "http://localhost:11434"
outline:
  hierarchical: true
  min_chapters: {min_chapters}
  max_chapters: {min_chapters + 5}
quality:
  score_threshold: {score_threshold}
""")
                    dashboard_logs.append(f"[green]✓[/green] target_word_count set to {target_words}")
                    dashboard_logs.append(f"[green]✓[/green] min_chapters set to {min_chapters}")
                    dashboard_logs.append(f"[green]✓[/green] score_threshold set to {score_threshold}")
                    live.update(self.draw_dashboard(name, "configure", "Complete", 1, 1, 100.0, 0, ""))
                    return f"Book '{name}' configured successfully: target_word_count={target_words}, min_chapters={min_chapters}, score_threshold={score_threshold}."
                except Exception as e:
                    return f"Error writing config: {e}"

        elif action == "run_research":
            dashboard = self.draw_dashboard(name, "research", "Ingesting reference documents...", 0, 10, 0.0, 0, "Scanning files in books/research...")
            with Live(dashboard, refresh_per_second=4, transient=True) as live:
                try:
                    coordinator = WorkflowCoordinator(book_dir)
                    from atlas.research.ingest import ResearchIngester
                    ingester = ResearchIngester(coordinator.mem)
                    
                    default_research_dir = os.path.join(book_dir, "research")
                    dashboard_logs.append(f"Scanning directory: {default_research_dir}...")
                    live.update(self.draw_dashboard(name, "research", "Chunking & embedding files...", 2, 10, 0.0, 0, "Generating embeddings..."))
                    
                    chunks = ingester.ingest_directory(default_research_dir)
                    dashboard_logs.append(f"[green]✓[/green] Loaded {chunks} text segments into vector memory.")
                    live.update(self.draw_dashboard(name, "research", "Complete", 10, 10, 100.0, 0, ""))
                    return f"Research complete. Loaded {chunks} text segments into vector knowledge base."
                except Exception as e:
                    return f"Error ingesting research: {e}"

        elif action == "run_outline":
            topic = action_dict.get("topic", "General topic")
            desc = action_dict.get("desc", "Commercial book")
            
            dashboard = self.draw_dashboard(name, "outline", "Generating Outline & Bible...", 0, 4, 0.0, 0, "Analyzing target demographic...")
            with Live(dashboard, refresh_per_second=4, transient=True) as live:
                try:
                    coordinator = WorkflowCoordinator(book_dir)
                    
                    dashboard_logs.append(f"Target topic: '{topic}'")
                    dashboard_logs.append("Phase 1: Running market research agent...")
                    live.update(self.draw_dashboard(name, "outline", "Running market profiling...", 1, 4, 0.0, 0, "Synthesizing style guide rules..."))
                    coordinator.run_market_research(topic, desc)
                    
                    dashboard_logs.append("[green]✓[/green] Brand Bible generated.")
                    dashboard_logs.append("Phase 2: Running skeleton outlines...")
                    live.update(self.draw_dashboard(name, "outline", "Synthesizing skeleton hierarchy...", 2, 4, 0.0, 0, "Expanding outlines to chapters..."))
                    
                    coordinator.generate_outline()
                    dashboard_logs.append("[green]✓[/green] Section mapping completed.")
                    
                    outline_path = os.path.join(book_dir, "outline.md")
                    outline_text = ""
                    if os.path.exists(outline_path):
                        with open(outline_path, "r", encoding="utf-8") as f:
                            outline_text = f.read()
                    
                    dashboard_logs.append("[green]✓[/green] Outline saved in outline.md.")
                    live.update(self.draw_dashboard(name, "outline", "Complete", 4, 4, 100.0, 0, ""))
                    return f"Outline generated successfully!\n\nOutline preview:\n{outline_text[:1000]}..."
                except Exception as e:
                    return f"Error generating outline: {e}"

        elif action == "run_writing_loop":
            max_sections = action_dict.get("max_sections", 1)
            
            dashboard = self.draw_dashboard(name, "writing", "Scanning outline...", 0, 1, 0.0, 0, "Checking SQLite outline data...")
            with Live(dashboard, refresh_per_second=4, transient=True) as live:
                try:
                    coordinator = WorkflowCoordinator(book_dir)
                    db = coordinator.mem.db
                    chapters = db.get_all_chapters()
                    
                    if not chapters:
                        return "Error: Outline must be completed before writing. Run outline first."
                    
                    # Calculate total pending sections
                    all_sections = []
                    completed_count = 0
                    total_words = 0
                    total_score = 0.0
                    scored_count = 0
                    
                    for ch in chapters:
                        sec_list = db.get_sections_for_chapter(ch["id"])
                        for s in sec_list:
                            all_sections.append((ch, s))
                            total_words += s.get("word_count", 0)
                            if s.get("status") == "final":
                                completed_count += 1
                            if s.get("quality_score"):
                                total_score += s["quality_score"]
                                scored_count += 1
                    
                    total_sections = len(all_sections)
                    avg_score = round(total_score / scored_count, 1) if scored_count > 0 else 0.0
                    
                    dashboard_logs.append(f"Loaded manuscript map: {total_sections} sections total.")
                    dashboard_logs.append(f"Completed sections: {completed_count}/{total_sections}")
                    live.update(self.draw_dashboard(name, "writing", "Writing chapter sections...", completed_count, total_sections, avg_score, total_words, ""))
                    
                    # Run writing loops incrementally so progress bar updates live!
                    written_in_this_run = 0
                    for ch, sec in all_sections:
                        if sec["status"] == "final":
                            continue
                        if written_in_this_run >= max_sections:
                            break
                            
                        # Update UI status
                        curr_desc = f"Writing Ch{ch['sequence_order']} Sec{sec['sequence_order']}: {sec['title']}"
                        dashboard_logs.append(f"Processing Section: '{sec['title']}'...")
                        live.update(self.draw_dashboard(name, "writing", curr_desc, completed_count, total_sections, avg_score, total_words, "Agent drafting & copyediting..."))
                        
                        # Process single section
                        coordinator._process_single_section(ch, sec)
                        
                        # Recalculate stats after processing
                        db_sec = db.get_section(sec["id"])
                        if db_sec and db_sec.get("status") == "final":
                            completed_count += 1
                            
                        # Update totals
                        total_words = 0
                        total_score = 0.0
                        scored_count = 0
                        for c in chapters:
                            for s in db.get_sections_for_chapter(c["id"]):
                                total_words += s.get("word_count", 0)
                                if s.get("quality_score"):
                                    total_score += s["quality_score"]
                                    scored_count += 1
                                    
                        avg_score = round(total_score / scored_count, 1) if scored_count > 0 else 0.0
                        written_in_this_run += 1
                        
                        live.update(self.draw_dashboard(name, "writing", curr_desc, completed_count, total_sections, avg_score, total_words, ""))
                    
                    live.update(self.draw_dashboard(name, "writing", "Complete", completed_count, total_sections, avg_score, total_words, ""))
                    return f"Writing loop finished. Finalized {written_in_this_run} sections during this execution. Total: {completed_count}/{total_sections} finalized."
                except Exception as e:
                    return f"Error in writing loop: {e}"

        elif action == "run_export":
            dashboard = self.draw_dashboard(name, "export", "Compiling exports...", 0, 4, 100.0, 0, "Packaging file layouts...")
            with Live(dashboard, refresh_per_second=4, transient=True) as live:
                try:
                    coordinator = WorkflowCoordinator(book_dir)
                    coordinator.compile_exports()
                    
                    dashboard_logs.append("[green]✓[/green] Manuscript compiled as Markdown.")
                    dashboard_logs.append("[green]✓[/green] EPUB generated.")
                    dashboard_logs.append("[green]✓[/green] DOCX file packaged.")
                    dashboard_logs.append("[green]✓[/green] Print-PDF HTML output saved.")
                    
                    live.update(self.draw_dashboard(name, "export", "Complete", 4, 4, 100.0, 100, ""))
                    return f"Export completed successfully. Look inside books/{name}/exports/ for EPUB, Markdown, Word Doc, and PDF formats."
                except Exception as e:
                    return f"Error exporting manuscript: {e}"

        elif action == "get_stats":
            with console.status("[yellow]Retrieving project statistics...[/yellow]"):
                try:
                    coordinator = WorkflowCoordinator(book_dir)
                    db = coordinator.mem.db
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
                    return f"Status stats: stage={coordinator.progress['stage']}, completed={completed_sections}/{total_sections}, word_count={total_words}, average_quality_score={avg_score}."
                except Exception as e:
                    return f"Error getting stats: {e}"

        else:
            return f"Error: Unknown action '{action}'."

    def _select_or_create_book(self) -> Optional[str]:
        while True:
            books_dir = "books"
            existing_books = []
            if os.path.exists(books_dir):
                existing_books = [d for d in os.listdir(books_dir) if os.path.isdir(os.path.join(books_dir, d)) and not d.startswith(".")]

            console.print("\n[bold cyan]=== PROJECT SELECTION ===[/bold cyan]")
            options = []
            if existing_books:
                console.print("[bold white]Existing Book Projects:[/bold white]")
                for idx, name in enumerate(existing_books, 1):
                    console.print(f"  [bold green]{idx}[/bold green]. {name}")
                    options.append(str(idx))
                console.print(f"  [bold green]N[/bold green]. Start a new book project")
                console.print(f"  [bold green]E[/bold green]. Exit")
            else:
                console.print("[dim]No existing book projects found.[/dim]")
                console.print("  [bold green]N[/bold green]. Start a new book project")
                console.print("  [bold green]E[/bold green]. Exit")

            choice = console.input("\nChoose an option: ").strip().lower()

            if choice == 'e':
                return None
            elif choice == 'n':
                return self._create_new_book_flow()
            elif existing_books and choice.isdigit() and 1 <= int(choice) <= len(existing_books):
                return existing_books[int(choice) - 1]
            else:
                console.print("[red]Invalid choice. Please try again.[/red]")

    def _create_new_book_flow(self) -> Optional[str]:
        console.print("\n[bold cyan]=== START A NEW BOOK PROJECT ===[/bold cyan]")
        
        while True:
            name = console.input("Enter the Name of your new book (PascalCase, e.g. FitnessBook): ").strip()
            if not name:
                console.print("[yellow]Project creation cancelled.[/yellow]")
                return None
            if re.match(r"^[A-Z][a-zA-Z0-9]*$", name):
                break
            console.print("[red]Please enter a valid PascalCase folder name (letters/numbers only, starting with an uppercase letter).[/red]")

        topic = console.input("Enter the Topic/Core Idea (e.g. Hypertrophy for men): ").strip()
        if not topic:
            console.print("[yellow]Project creation cancelled.[/yellow]")
            return None

        desc = console.input("Enter a brief Description (demographic, goals, target length): ").strip()
        if not desc:
            console.print("[yellow]Project creation cancelled.[/yellow]")
            return None

        words_input = console.input("Enter target word count [default 6000]: ").strip()
        target_words = int(words_input) if words_input.isdigit() else 6000

        chapters_input = console.input("Enter target minimum chapters [default 5]: ").strip()
        min_chapters = int(chapters_input) if chapters_input.isdigit() else 5

        # Initialize Book folder and default book.yaml
        console.print(f"\n[*] Initializing '{name}'...")
        init_res = self.execute_action({"action": "init_book", "name": name})
        console.print(init_res)

        # Write overrides to book.yaml
        console.print(f"[*] Configuring overrides for target word count {target_words}...")
        config_res = self.execute_action({
            "action": "configure_book",
            "name": name,
            "target_word_count": target_words,
            "min_chapters": min_chapters,
            "score_threshold": 80.0
        })
        console.print(config_res)

        # Generate Outline
        console.print(f"\n[*] Generating Outline & Bible (calling Ollama with your idea, this might take a moment)...")
        outline_res = self.execute_action({
            "action": "run_outline",
            "name": name,
            "topic": topic,
            "desc": desc
        })
        console.print(outline_res)

        return name

    def _main_menu(self, book_name: str) -> None:
        while True:
            book_dir = os.path.abspath(os.path.join("books", book_name))
            try:
                coordinator = WorkflowCoordinator(book_dir)
                db = coordinator.mem.db
                
                chapters = db.get_all_chapters()
                total_sections = 0
                completed_sections = 0
                total_words = 0
                total_score = 0.0
                scored_sections = 0
                
                for ch in chapters:
                    sec_list = db.get_sections_for_chapter(ch["id"])
                    total_sections += len(sec_list)
                    for s in sec_list:
                        total_words += s.get("word_count", 0)
                        if s.get("status") == "final":
                            completed_sections += 1
                        if s.get("quality_score"):
                            total_score += s["quality_score"]
                            scored_sections += 1
                
                avg_score = round(total_score / scored_sections, 1) if scored_sections > 0 else 0.0
                stage = coordinator.progress.get("stage", "unknown")
            except Exception as e:
                console.print(f"[red]Error loading book progress metadata: {e}[/red]")
                chapters = []
                total_sections = 0
                completed_sections = 0
                total_words = 0
                avg_score = 0.0
                stage = "unknown"

            # Draw menu dashboard
            console.print(Panel(
                f"  * Workflow Stage: [bold yellow]{stage.upper()}[/bold yellow]\n"
                f"  * Total Chapters: {len(chapters)}\n"
                f"  * Completed Sections: {completed_sections} / {total_sections}\n"
                f"  * Total Word Count: {total_words:,} words\n"
                f"  * Average Quality Score: {avg_score}%\n",
                title=f"Book Cockpit: [bold green]'{book_name}'[/bold green]",
                box=box.ROUNDED,
                border_style="cyan"
            ))

            console.print("[bold white]What would you like to do?[/bold white]")
            console.print("  [bold green]1[/bold green]. Ingest Research files (from books/<Name>/research/)")
            console.print("  [bold green]2[/bold green]. Regenerate Outline & Brand Bible")
            console.print("  [bold green]3[/bold green]. Run Autonomous Writing Loop (Draft all sections without stopping)")
            console.print("  [bold green]4[/bold green]. Write Section by Section (Draft a specific number of sections)")
            console.print("  [bold green]5[/bold green]. Export Manuscript (Pack to Markdown, EPUB, DOCX, PDF)")
            console.print("  [bold green]6[/bold green]. Switch to a different book project")
            console.print("  [bold green]7[/bold green]. Exit")

            choice = console.input("\nEnter your choice [1-7]: ").strip()

            if choice == "1":
                console.print(f"\n[*] Scanning & ingesting files in books/{book_name}/research/...")
                res = self.execute_action({"action": "run_research", "name": book_name})
                console.print(res)
            elif choice == "2":
                topic = console.input("Enter topic/idea: ").strip()
                desc = console.input("Enter description: ").strip()
                if topic and desc:
                    res = self.execute_action({
                        "action": "run_outline",
                        "name": book_name,
                        "topic": topic,
                        "desc": desc
                    })
                    console.print(res)
                else:
                    console.print("[red]Topic and Description are required to outline.[/red]")
            elif choice == "3":
                console.print(f"\n[*] Launching autonomous writing loop. Running until manuscript complete...")
                res = self.execute_action({
                    "action": "run_writing_loop",
                    "name": book_name,
                    "max_sections": 999
                })
                console.print(res)
            elif choice == "4":
                num_input = console.input("How many sections would you like to write in this run? [default 1]: ").strip()
                max_sec = int(num_input) if num_input.isdigit() else 1
                console.print(f"\n[*] Running writing phase for {max_sec} sections...")
                res = self.execute_action({
                    "action": "run_writing_loop",
                    "name": book_name,
                    "max_sections": max_sec
                })
                console.print(res)
            elif choice == "5":
                console.print(f"\n[*] Packaging manuscript formats...")
                res = self.execute_action({"action": "run_export", "name": book_name})
                console.print(res)
            elif choice == "6":
                new_book = self._select_or_create_book()
                if new_book:
                    book_name = new_book
                else:
                    console.print("[yellow]Exiting Atlas Companion. Goodbye![/yellow]")
                    return
            elif choice == "7":
                console.print("[yellow]Exiting Atlas Companion. Goodbye![/yellow]")
                return
            else:
                console.print("[red]Invalid choice. Enter a number between 1 and 7.[/red]")

    def run_chat_loop(self) -> None:
        console.print(Panel(
            "[bold green]Welcome to the Atlas Companion![/bold green]\n"
            "This guided publishing assistant will walk you through creating, outlining, writing, and exporting your book.",
            title="Atlas Companion",
            box=box.DOUBLE
        ))

        book_name = self._select_or_create_book()
        if not book_name:
            console.print("[yellow]Exiting Atlas Companion. Goodbye![/yellow]")
            return

        self._main_menu(book_name)


if __name__ == "__main__":
    cli = AtlasChatCLI()
    cli.run_chat_loop()
