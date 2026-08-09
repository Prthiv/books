"""Local Atlas web dashboard server."""

from __future__ import annotations

import json
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict
from urllib.parse import unquote, urlparse

from atlas.web.jobs import JobType, book_stats, init_book_project, job_manager, list_books


HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Atlas Studio</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #0b1020;
      --panel: rgba(15, 23, 42, 0.82);
      --line: rgba(148, 163, 184, 0.18);
      --text: #e5e7eb;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-2: #22c55e;
      --danger: #f97316;
      --shadow: 0 20px 60px rgba(0, 0, 0, 0.35);
      --radius: 20px;
    }

    * { box-sizing: border-box; }
    html, body { height: 100%; }
    body {
      margin: 0;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background:
        radial-gradient(circle at top left, rgba(56, 189, 248, 0.18), transparent 28%),
        radial-gradient(circle at top right, rgba(34, 197, 94, 0.14), transparent 25%),
        linear-gradient(160deg, #050816 0%, #0b1020 45%, #111827 100%);
      color: var(--text);
    }

    .app {
      display: grid;
      grid-template-columns: 290px 1fr;
      min-height: 100vh;
    }

    .sidebar {
      padding: 22px;
      border-right: 1px solid var(--line);
      background: rgba(2, 6, 23, 0.56);
      backdrop-filter: blur(14px);
    }

    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 20px;
    }

    .brand-mark {
      width: 42px;
      height: 42px;
      border-radius: 14px;
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      box-shadow: 0 10px 30px rgba(56, 189, 248, 0.3);
    }

    .brand h1 { margin: 0; font-size: 1.05rem; letter-spacing: 0.02em; }
    .brand p { margin: 3px 0 0; color: var(--muted); font-size: 0.84rem; }

    .card {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      box-shadow: var(--shadow);
      backdrop-filter: blur(16px);
    }

    .book-list { display: grid; gap: 10px; margin-top: 14px; }

    .book-item {
      width: 100%;
      border: 1px solid transparent;
      border-radius: 16px;
      background: rgba(15, 23, 42, 0.7);
      color: var(--text);
      padding: 12px 14px;
      text-align: left;
      cursor: pointer;
      transition: transform 120ms ease, border-color 120ms ease, background 120ms ease;
    }

    .book-item:hover { transform: translateY(-1px); border-color: rgba(56, 189, 248, 0.35); }
    .book-item.active { border-color: rgba(56, 189, 248, 0.65); background: rgba(8, 47, 73, 0.72); }
    .book-item .name { display: block; font-weight: 700; }
    .book-item .meta { display: block; color: var(--muted); font-size: 0.82rem; margin-top: 4px; }

    .content {
      padding: 22px;
      display: grid;
      gap: 18px;
      grid-template-rows: auto auto 1fr;
    }

    .header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 20px;
    }

    .header h2 { margin: 0; font-size: 1.7rem; letter-spacing: -0.03em; }
    .header p { margin: 8px 0 0; color: var(--muted); max-width: 72ch; line-height: 1.5; }

    .grid { display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 18px; min-height: 0; }
    .panel { padding: 18px; }
    .panel h3 { margin: 0 0 14px; font-size: 1rem; }

    .stats {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }

    .stat {
      border: 1px solid var(--line);
      border-radius: 16px;
      background: rgba(15, 23, 42, 0.74);
      padding: 12px;
    }

    .stat span { display: block; color: var(--muted); font-size: 0.8rem; margin-bottom: 6px; }
    .stat strong { font-size: 1.05rem; }

    .composer { display: grid; gap: 10px; padding: 16px; margin-bottom: 18px; }
    .row { display: grid; grid-template-columns: 1.2fr 0.8fr; gap: 10px; }

    .composer input, .composer textarea, .composer select {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 14px;
      background: rgba(2, 6, 23, 0.82);
      color: var(--text);
      padding: 12px 14px;
      font: inherit;
      outline: none;
    }

    .composer textarea { min-height: 96px; resize: vertical; }
    .actions { display: flex; flex-wrap: wrap; gap: 10px; }

    .btn {
      border: 0;
      border-radius: 999px;
      padding: 11px 15px;
      font-weight: 650;
      cursor: pointer;
      transition: transform 120ms ease, opacity 120ms ease;
    }

    .btn:hover { transform: translateY(-1px); }
    .btn.primary { background: linear-gradient(135deg, var(--accent), #0ea5e9); color: #06121f; }
    .btn.success { background: linear-gradient(135deg, #22c55e, #16a34a); color: #05160a; }
    .btn.neutral { background: rgba(148, 163, 184, 0.16); color: var(--text); border: 1px solid var(--line); }
    .btn.warn { background: linear-gradient(135deg, #fb923c, #f97316); color: #1d1205; }
    .btn:disabled { cursor: not-allowed; opacity: 0.5; transform: none; }

    .jobs { display: grid; gap: 12px; }
    .job {
      border: 1px solid var(--line);
      border-radius: 18px;
      background: rgba(15, 23, 42, 0.74);
      padding: 14px;
    }

    .job-top {
      display: flex;
      justify-content: space-between;
      gap: 10px;
      align-items: center;
      margin-bottom: 8px;
    }

    .badge {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      border-radius: 999px;
      padding: 6px 10px;
      font-size: 0.76rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }

    .badge.running { background: rgba(56, 189, 248, 0.16); color: #7dd3fc; }
    .badge.completed { background: rgba(34, 197, 94, 0.16); color: #86efac; }
    .badge.failed, .badge.cancelled { background: rgba(249, 115, 22, 0.16); color: #fdba74; }
    .badge.queued { background: rgba(148, 163, 184, 0.16); color: #cbd5e1; }

    .logs {
      min-height: 420px;
      max-height: 66vh;
      overflow: auto;
      background: rgba(2, 6, 23, 0.72);
      border: 1px solid var(--line);
      border-radius: 18px;
      padding: 14px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.86rem;
      line-height: 1.45;
      white-space: pre-wrap;
    }

    .muted { color: var(--muted); }

    @media (max-width: 1100px) {
      .app { grid-template-columns: 1fr; }
      .sidebar { border-right: 0; border-bottom: 1px solid var(--line); }
      .grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="app">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark"></div>
        <div>
          <h1>Atlas Studio</h1>
          <p>Local book loop control room</p>
        </div>
      </div>

      <div class="card panel">
        <h3>Books</h3>
        <div class="muted" style="margin-bottom:10px;">Select a project or create a new one.</div>
        <div id="bookList" class="book-list"></div>
      </div>

      <div class="card panel" style="margin-top:16px;">
        <h3>New Book</h3>
        <div class="composer" style="padding:0; margin:0; background:transparent; border:none;">
          <input id="newBookName" placeholder="FitnessBook" />
          <input id="newBookWords" type="number" min="1000" step="1000" value="50000" />
          <button class="btn primary" id="createBookBtn">Create project</button>
        </div>
      </div>
    </aside>

    <main class="content">
      <section class="header">
        <div>
          <h2 id="bookTitle">Pick a book to continue</h2>
          <p id="bookSummary">The dashboard mirrors the Atlas pipeline: research, outline, write, review, export. Launch it from one place and keep the logs visible while the agent loop runs.</p>
        </div>
        <div class="card panel" style="min-width: 290px;">
          <h3 style="margin-bottom:10px;">Selected</h3>
          <div id="selectedBookMeta" class="muted">No book selected.</div>
        </div>
      </section>

      <section class="grid">
        <div class="card panel">
          <h3>Control Strip</h3>
          <div class="composer">
            <div class="row">
              <input id="topicInput" placeholder="Topic or title, like: Hybrid Muscle Building" />
              <select id="jobTypeSelect">
                <option value="full">Full pipeline</option>
                <option value="outline">Research + outline</option>
                <option value="write">Autonomous writing loop</option>
                <option value="export">Export only</option>
                <option value="research">Research ingest</option>
              </select>
            </div>
            <textarea id="descriptionInput" placeholder="Goal or description. Example: commercial ebook for beginner lifters who want hypertrophy without confusion."></textarea>
            <div class="actions">
              <button class="btn success" id="runJobBtn">Run job</button>
              <button class="btn neutral" id="refreshBtn">Refresh</button>
              <button class="btn warn" id="cancelJobBtn">Cancel active job</button>
            </div>
          </div>

          <div class="stats" id="statsGrid"></div>

          <h3>Jobs</h3>
          <div id="jobsList" class="jobs"></div>
        </div>

        <div class="card panel">
          <h3>Live Logs</h3>
          <div id="logHeader" class="muted" style="margin-bottom:10px;">Select a job to inspect its output.</div>
          <div id="logs" class="logs"></div>
        </div>
      </section>
    </main>
  </div>

  <script>
    window.__ATLAS__ = { initialBooks: __INITIAL_BOOKS__ };
  </script>
  <script>
    const state = {
      books: window.__ATLAS__.initialBooks || [],
      selectedBook: null,
      selectedJob: null,
      jobs: [],
      stats: null,
    };

    const el = (id) => document.getElementById(id);
    const esc = (text) => String(text ?? "");

    function renderBooks() {
      const container = el("bookList");
      container.innerHTML = "";
      if (!state.books.length) {
        container.innerHTML = '<div class="muted">No books yet. Create one on the left.</div>';
        return;
      }
      for (const book of state.books) {
        const button = document.createElement("button");
        button.className = `book-item ${state.selectedBook === book.name ? "active" : ""}`;
        button.innerHTML = `<span class="name">${esc(book.title || book.name)}</span><span class="meta">${esc(book.stage)} · ${esc(book.completed_sections || 0)}/${esc(book.total_sections || 0)} sections · ${esc(book.total_words || 0)} words</span>`;
        button.onclick = () => selectBook(book.name);
        container.appendChild(button);
      }
    }

    function renderStats() {
      const grid = el("statsGrid");
      grid.innerHTML = "";
      if (!state.stats) {
        grid.innerHTML = '<div class="muted">Load a book to see progress metrics.</div>';
        return;
      }
      const items = [
        ["Workflow", state.stats.stage || "unknown"],
        ["Progress", `${state.stats.completed_sections || 0} / ${state.stats.total_sections || 0}`],
        ["Words", `${state.stats.total_words || 0}`],
        ["Pages", `${state.stats.est_pages || 0}`],
        ["Done", `${state.stats.progress_pct || 0}%`],
      ];
      for (const [label, value] of items) {
        const div = document.createElement("div");
        div.className = "stat";
        div.innerHTML = `<span>${esc(label)}</span><strong>${esc(value)}</strong>`;
        grid.appendChild(div);
      }
    }

    function renderJobs() {
      const container = el("jobsList");
      const jobs = state.selectedBook ? state.jobs.filter((job) => job.book_name === state.selectedBook) : state.jobs;
      container.innerHTML = "";
      if (!jobs.length) {
        container.innerHTML = '<div class="muted">No jobs yet. Launch a pipeline from the control strip.</div>';
        return;
      }
      for (const job of jobs) {
        const card = document.createElement("div");
        card.className = "job";
        const statusLabel = job.status || "unknown";
        card.innerHTML = `
          <div class="job-top">
            <div>
              <strong>${esc(job.job_type)}</strong>
              <div class="muted">${esc(job.book_name)} · ${esc(job.id)}</div>
            </div>
            <span class="badge ${esc(statusLabel)}">${esc(statusLabel)}</span>
          </div>
          <div class="muted" style="margin-bottom:10px;">${esc(job.topic || job.description || "No description")}</div>
          <div class="actions">
            <button class="btn neutral" data-job="${esc(job.id)}">View logs</button>
            <button class="btn warn" data-cancel="${esc(job.id)}" ${job.status === "running" || job.status === "queued" ? "" : "disabled"}>Cancel</button>
          </div>
        `;
        card.querySelector('[data-job]').onclick = () => selectJob(job.id);
        card.querySelector('[data-cancel]').onclick = () => cancelJob(job.id);
        container.appendChild(card);
      }
    }

    function renderLogs() {
      const logs = el("logs");
      const header = el("logHeader");
      if (!state.selectedJob) {
        logs.textContent = "";
        header.textContent = "Select a job to inspect its output.";
        return;
      }
      const job = state.jobs.find((item) => item.id === state.selectedJob);
      if (!job) {
        logs.textContent = "";
        header.textContent = "Job no longer available.";
        return;
      }
      header.textContent = `${job.job_type} · ${job.book_name} · ${job.status} · ${job.log_count || 0} lines`;
      logs.textContent = (job.logs || []).map((entry) => `[${entry.ts}] ${entry.line}`).join("\n");
      logs.scrollTop = logs.scrollHeight;
    }

    async function api(path, options = {}) {
      const response = await fetch(path, {
        headers: { "Content-Type": "application/json" },
        ...options,
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.error || payload.detail || response.statusText);
      }
      return payload;
    }

    async function refresh() {
      const [books, jobs] = await Promise.all([api("/api/books"), api("/api/jobs")]);
      state.books = books.books || [];
      state.jobs = jobs.jobs || [];
      if (state.selectedBook) {
        state.stats = await api(`/api/books/${encodeURIComponent(state.selectedBook)}/stats`);
      }
      if (state.selectedJob && !state.jobs.some((job) => job.id === state.selectedJob)) {
        state.selectedJob = null;
      }
      renderBooks();
      renderStats();
      renderJobs();
      renderLogs();
      if (state.selectedBook) {
        const selected = state.books.find((book) => book.name === state.selectedBook);
        if (selected) {
          el("bookTitle").textContent = selected.title || selected.name;
          el("bookSummary").textContent = `${selected.stage} · ${selected.completed_sections || 0}/${selected.total_sections || 0} sections complete · ${selected.total_words || 0} words`;
          el("selectedBookMeta").textContent = `${selected.name} · ${selected.est_pages || 0} est. pages`;
        }
      }
    }

    async function selectBook(name) {
      state.selectedBook = name;
      state.stats = await api(`/api/books/${encodeURIComponent(name)}/stats`);
      const selected = state.books.find((book) => book.name === name) || { name };
      el("bookTitle").textContent = selected.title || selected.name;
      el("bookSummary").textContent = `${state.stats.stage || "unknown"} · ${state.stats.completed_sections || 0}/${state.stats.total_sections || 0} sections complete · ${state.stats.total_words || 0} words`;
      el("selectedBookMeta").textContent = `${selected.name} · ${state.stats.est_pages || 0} est. pages`;
      renderBooks();
      renderStats();
      renderJobs();
      renderLogs();
    }

    async function selectJob(jobId) {
      state.selectedJob = jobId;
      await refresh();
    }

    async function createBook() {
      const name = el("newBookName").value.trim();
      const target_word_count = Number(el("newBookWords").value || 50000);
      if (!name) {
        alert("Enter a book name first.");
        return;
      }
      await api("/api/books", {
        method: "POST",
        body: JSON.stringify({ name, target_word_count }),
      });
      el("newBookName").value = "";
      await refresh();
      await selectBook(name);
    }

    async function runJob() {
      const book_name = state.selectedBook || el("newBookName").value.trim();
      if (!book_name) {
        alert("Create or select a book first.");
        return;
      }
      await api("/api/jobs", {
        method: "POST",
        body: JSON.stringify({
          book_name,
          job_type: el("jobTypeSelect").value,
          topic: el("topicInput").value.trim(),
          description: el("descriptionInput").value.trim(),
          target_word_count: Number(el("newBookWords").value || 50000),
          auto_export: true,
        }),
      });
      await refresh();
      const newest = state.jobs.find((job) => job.book_name === book_name);
      if (newest) {
        state.selectedJob = newest.id;
      }
      await refresh();
    }

    async function cancelJob(jobId) {
      await api(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" });
      await refresh();
    }

    el("createBookBtn").onclick = createBook;
    el("runJobBtn").onclick = runJob;
    el("refreshBtn").onclick = refresh;
    el("cancelJobBtn").onclick = async () => {
      const running = state.jobs.find((job) => job.status === "running" || job.status === "queued");
      if (!running) {
        alert("No active job to cancel.");
        return;
      }
      await cancelJob(running.id);
    };

    refresh().catch((error) => {
      console.error(error);
      document.body.insertAdjacentHTML("afterbegin", `<div style="padding:16px;color:#fca5a5;">Dashboard failed to load: ${esc(error.message)}</div>`);
    });

    setInterval(() => {
      refresh().catch(console.error);
    }, 2500);
  </script>
</body>
</html>
"""


class AtlasDashboardHandler(BaseHTTPRequestHandler):
    server_version = "AtlasStudio/0.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if path == "/":
            self._send_html()
            return
        if path == "/api/books":
            self._send_json({"books": list_books()})
            return
        if path == "/api/jobs":
            self._send_json({"jobs": job_manager.list_jobs()})
            return
        if path.startswith("/api/books/") and path.endswith("/stats"):
            name = self._extract_book_name(path, "/api/books/", "/stats")
            if name is None:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "Invalid book path.")
                return
            self._send_json(book_stats(name))
            return
        if path.startswith("/api/jobs/"):
            job_id = path.split("/api/jobs/", 1)[1]
            job = job_manager.get_job(job_id)
            if not job:
                self._send_error_json(HTTPStatus.NOT_FOUND, "Job not found.")
                return
            self._send_json(job.snapshot())
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, "Not found.")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        payload = self._read_json()

        if path == "/api/books":
            name = str(payload.get("name", "")).strip()
            target_word_count = int(payload.get("target_word_count", 50000))
            if not name:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "Book name is required.")
                return
            init_book_project(name, target_word_count=target_word_count)
            self._send_json({"book": book_stats(name)})
            return

        if path == "/api/jobs":
            book_name = str(payload.get("book_name", "")).strip()
            job_type_value = str(payload.get("job_type", "full")).strip().lower()
            topic = str(payload.get("topic", "")).strip()
            description = str(payload.get("description", "")).strip()
            target_word_count = int(payload.get("target_word_count", 50000))
            auto_export = bool(payload.get("auto_export", True))
            if not book_name:
                self._send_error_json(HTTPStatus.BAD_REQUEST, "Book name is required.")
                return
            try:
                job_type = JobType(job_type_value)
            except ValueError:
                self._send_error_json(HTTPStatus.BAD_REQUEST, f"Invalid job type: {job_type_value}")
                return
            init_book_project(book_name, target_word_count=target_word_count)
            try:
                job = job_manager.start_job(
                    book_name,
                    job_type,
                    topic=topic,
                    description=description,
                    target_word_count=target_word_count,
                    auto_export=auto_export,
                )
            except Exception as exc:
                self._send_error_json(HTTPStatus.CONFLICT, str(exc))
                return
            self._send_json({"job": job.snapshot()})
            return

        if path.startswith("/api/jobs/") and path.endswith("/cancel"):
            job_id = path.split("/api/jobs/", 1)[1].rsplit("/cancel", 1)[0]
            if job_manager.cancel_job(job_id):
                job = job_manager.get_job(job_id)
                self._send_json({"job": job.snapshot() if job else {}})
                return
            self._send_error_json(HTTPStatus.NOT_FOUND, "Job is not running.")
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, "Not found.")

    def _send_html(self) -> None:
        initial_books = json.dumps(list_books(), ensure_ascii=True)
        html = HTML_TEMPLATE.replace("__INITIAL_BOOKS__", initial_books)
        data = html.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, payload: Dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_error_json(self, status: HTTPStatus, message: str) -> None:
        data = json.dumps({"error": message}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def _extract_book_name(self, path: str, prefix: str, suffix: str) -> str | None:
        if not (path.startswith(prefix) and path.endswith(suffix)):
            return None
        raw_name = path[len(prefix) : -len(suffix)]
        return unquote(raw_name.strip("/")) or None


def run_web_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = ThreadingHTTPServer((host, port), AtlasDashboardHandler)
    print(f"[*] Atlas dashboard running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("[!] Dashboard stopped.")
    finally:
        server.server_close()