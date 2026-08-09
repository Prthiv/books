"""
Background job runner for the Atlas web dashboard.

Each book pipeline runs in a daemon thread. Logs are tee'd from stdout so
existing coordinator print() calls show up in the UI without refactoring agents.
"""

from __future__ import annotations

import io
import os
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from atlas.coordinator.coordinator import WorkflowCoordinator
from atlas.research.ingest import ResearchIngester


class JobType(str, Enum):
    FULL = "full"
    OUTLINE = "outline"
    WRITE = "write"
    EXPORT = "export"
    RESEARCH = "research"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def get_book_dir(name: str) -> str:
    return os.path.abspath(os.path.join("books", name))


def init_book_project(name: str, target_word_count: int = 50000) -> str:
    book_dir = get_book_dir(name)
    os.makedirs(os.path.join(book_dir, "research"), exist_ok=True)
    os.makedirs(os.path.join(book_dir, "chapters"), exist_ok=True)
    os.makedirs(os.path.join(book_dir, "summaries"), exist_ok=True)
    os.makedirs(os.path.join(book_dir, "exports"), exist_ok=True)
    os.makedirs(os.path.join(book_dir, "vector_db"), exist_ok=True)

    config_path = os.path.join(book_dir, "book.yaml")
    if not os.path.isfile(config_path):
        with open(config_path, "w", encoding="utf-8") as f:
            f.write(
                f"""# Atlas Book Configuration
title: "{name.replace('_', ' ')}"
author: "Atlas Publishing System"
target_word_count: {target_word_count}
model:
  name: "qwen2.5:latest"
  base_url: "http://localhost:11434"
outline:
  hierarchical: true
"""
            )
    return book_dir


def list_books() -> List[Dict[str, Any]]:
    books_root = os.path.abspath("books")
    if not os.path.isdir(books_root):
        return []

    results: List[Dict[str, Any]] = []
    for entry in sorted(os.listdir(books_root)):
        book_dir = os.path.join(books_root, entry)
        if not os.path.isdir(book_dir):
            continue
        stats = book_stats(entry)
        stats["name"] = entry
        results.append(stats)
    return results


def book_stats(name: str) -> Dict[str, Any]:
    book_dir = get_book_dir(name)
    stage = "unknown"
    total_words = 0
    total_sections = 0
    completed_sections = 0
    title = name

    progress_path = os.path.join(book_dir, "progress.json")
    if os.path.isfile(progress_path):
        import json

        with open(progress_path, "r", encoding="utf-8") as f:
            prog = json.load(f)
        stage = prog.get("stage", "init")

    if os.path.isdir(book_dir):
        try:
            coord = WorkflowCoordinator(book_dir)
            db = coord.mem.db
            title = db.get_metadata("book_title", name) or name
            stage = db.get_metadata("workflow_stage", stage) or stage
            for ch in db.get_all_chapters():
                for sec in db.get_sections_for_chapter(ch["id"]):
                    total_sections += 1
                    total_words += sec.get("word_count", 0) or 0
                    if sec.get("status") == "final":
                        completed_sections += 1
        except Exception:
            pass

    return {
        "title": title,
        "stage": stage,
        "total_words": total_words,
        "total_sections": total_sections,
        "completed_sections": completed_sections,
        "est_pages": max(0, total_words // 350),
        "progress_pct": (
            round(100 * completed_sections / total_sections, 1)
            if total_sections
            else 0
        ),
    }


@dataclass
class Job:
    id: str
    book_name: str
    job_type: JobType
    status: JobStatus = JobStatus.QUEUED
    created_at: str = field(default_factory=lambda: _now())
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    error: Optional[str] = None
    topic: str = ""
    description: str = ""
    logs: List[Dict[str, str]] = field(default_factory=list)
    _cancel: threading.Event = field(default_factory=threading.Event, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def append_log(self, line: str) -> None:
        line = line.rstrip("\n")
        if not line:
            return
        with self._lock:
            self.logs.append({"ts": _now(), "line": line})
            if len(self.logs) > 2000:
                self.logs = self.logs[-1500:]

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            logs_tail = list(self.logs[-80:])
        return {
            "id": self.id,
            "book_name": self.book_name,
            "job_type": self.job_type.value,
            "status": self.status.value,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "topic": self.topic,
            "description": self.description,
            "logs": logs_tail,
            "log_count": len(self.logs),
        }


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Tee(io.TextIOBase):
    """Capture stdout/stderr into job logs while still printing to console."""

    def __init__(self, original: io.TextIOBase, on_line: Callable[[str], None]):
        self._original = original
        self._on_line = on_line
        self._buf = ""

    def write(self, s: str) -> int:
        if not s:
            return 0
        self._original.write(s)
        self._original.flush()
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self._on_line(line)
        return len(s)

    def flush(self) -> None:
        self._original.flush()
        if self._buf.strip():
            self._on_line(self._buf)
            self._buf = ""


class JobManager:
    def __init__(self) -> None:
        self._jobs: Dict[str, Job] = {}
        self._lock = threading.Lock()
        self._active_book: Dict[str, str] = {}  # book_name -> job_id

    def list_jobs(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._lock:
            jobs = sorted(
                self._jobs.values(),
                key=lambda j: j.created_at,
                reverse=True,
            )[:limit]
        return [j.snapshot() for j in jobs]

    def get_job(self, job_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(job_id)

    def start_job(
        self,
        book_name: str,
        job_type: JobType,
        *,
        topic: str = "",
        description: str = "",
        target_word_count: int = 50000,
        auto_export: bool = True,
    ) -> Job:
        with self._lock:
            if book_name in self._active_book:
                active = self._jobs.get(self._active_book[book_name])
                if active and active.status in (JobStatus.QUEUED, JobStatus.RUNNING):
                    raise RuntimeError(
                        f"Book '{book_name}' already has a running job ({active.id})."
                    )

            job = Job(
                id=str(uuid.uuid4())[:8],
                book_name=book_name,
                job_type=job_type,
                topic=topic,
                description=description,
            )
            self._jobs[job.id] = job
            self._active_book[book_name] = job.id

        thread = threading.Thread(
            target=self._run_job,
            args=(job, target_word_count, auto_export),
            daemon=True,
            name=f"atlas-job-{job.id}",
        )
        thread.start()
        return job

    def cancel_job(self, job_id: str) -> bool:
        job = self.get_job(job_id)
        if not job or job.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
            return False
        job._cancel.set()
        job.status = JobStatus.CANCELLED
        job.finished_at = _now()
        job.append_log("[!] Cancel requested — will stop after current step.")
        return True

    def _run_job(
        self,
        job: Job,
        target_word_count: int,
        auto_export: bool,
    ) -> None:
        job.status = JobStatus.RUNNING
        job.started_at = _now()
        job.append_log(f"[*] Job {job.job_type.value} started for '{job.book_name}'")

        stdout_tee = _Tee(sys.stdout, job.append_log)
        stderr_tee = _Tee(sys.stderr, job.append_log)
        old_out, old_err = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = stdout_tee, stderr_tee

        try:
            init_book_project(job.book_name, target_word_count)
            book_dir = get_book_dir(job.book_name)
            coord = WorkflowCoordinator(book_dir)

            if job.job_type == JobType.RESEARCH:
                self._run_research(coord, job)
            elif job.job_type == JobType.OUTLINE:
                self._run_outline(coord, job)
            elif job.job_type == JobType.WRITE:
                self._run_write(coord, job)
            elif job.job_type == JobType.EXPORT:
                coord.compile_exports()
            elif job.job_type == JobType.FULL:
                self._run_full_pipeline(coord, job, auto_export)
            else:
                raise ValueError(f"Unknown job type: {job.job_type}")

            if job._cancel.is_set():
                job.status = JobStatus.CANCELLED
            else:
                job.status = JobStatus.COMPLETED
                job.append_log("[+] Job finished successfully.")

        except Exception as e:
            job.status = JobStatus.FAILED
            job.error = str(e)
            job.append_log(f"[ERROR] {e}")
        finally:
            stdout_tee.flush()
            stderr_tee.flush()
            sys.stdout, sys.stderr = old_out, old_err
            job.finished_at = _now()
            with self._lock:
                if self._active_book.get(job.book_name) == job.id:
                    del self._active_book[job.book_name]

    def _check_cancel(self, job: Job) -> None:
        if job._cancel.is_set():
            raise RuntimeError("Job cancelled by user.")

    def _run_research(self, coord: WorkflowCoordinator, job: Job) -> None:
        self._check_cancel(job)
        job.append_log("[*] Ingesting research folder...")
        ingester = ResearchIngester(coord.mem)
        research_dir = os.path.join(coord.book_dir, "research")
        chunks = ingester.ingest_directory(research_dir)
        job.append_log(f"[+] Loaded {chunks} research chunks into vector memory.")

    def _run_outline(self, coord: WorkflowCoordinator, job: Job) -> None:
        self._check_cancel(job)
        if not job.topic or not job.description:
            raise ValueError("Outline requires topic and description.")
        coord.run_market_research(job.topic, job.description)
        self._check_cancel(job)
        coord.generate_outline()

    def _run_write(self, coord: WorkflowCoordinator, job: Job) -> None:
        self._check_cancel(job)
        coord.run_writing_phase(autonomous=True)

    def _run_full_pipeline(
        self,
        coord: WorkflowCoordinator,
        job: Job,
        auto_export: bool,
    ) -> None:
        if not job.topic or not job.description:
            raise ValueError("Full pipeline requires topic and description.")

        coord.load_progress()
        stage = coord.progress.get("stage", "init")

        if stage in ("init", "research"):
            self._check_cancel(job)
            job.append_log("[*] Phase: Market research + Book Bible")
            coord.run_market_research(job.topic, job.description)
            coord.load_progress()
            stage = coord.progress["stage"]

        if stage in ("market_analysis", "outline_in_progress"):
            self._check_cancel(job)
            job.append_log("[*] Phase: Hierarchical outline")
            coord.generate_outline()
            coord.load_progress()
            stage = coord.progress["stage"]

        if stage in ("outline", "write_loop"):
            self._check_cancel(job)
            job.append_log("[*] Phase: Autonomous writing loop (runs until complete)")
            coord.run_writing_phase(autonomous=True)
            coord.load_progress()
            stage = coord.progress["stage"]

        if auto_export and stage == "completed":
            self._check_cancel(job)
            job.append_log("[*] Phase: Export manuscript")
            coord.compile_exports()

    def wait_for_logs(
        self,
        job_id: str,
        after: int,
        timeout: float = 30.0,
    ) -> tuple[List[Dict[str, str]], int, str]:
        """Poll until new log lines or job ends."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = self.get_job(job_id)
            if not job:
                return [], after, "missing"
            with job._lock:
                new_lines = job.logs[after:]
                total = len(job.logs)
                status = job.status.value
            if new_lines or status in (
                JobStatus.COMPLETED.value,
                JobStatus.FAILED.value,
                JobStatus.CANCELLED.value,
            ):
                return new_lines, total, status
            time.sleep(0.4)
        job = self.get_job(job_id)
        total = len(job.logs) if job else after
        status = job.status.value if job else "missing"
        return [], total, status


# Singleton used by FastAPI app
job_manager = JobManager()
