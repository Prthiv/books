# Custom Claude Code Rules for Atlas Workspace

You MUST follow these rules when operating in this repository:

1. **Local Execution Only**: Never call cloud-based model APIs. All model executions must run locally using the Ollama service.
2. **Orchestrate, Don't Write**: Do not generate book outline chapters, bible rules, or draft section markdown files inside the Claude Code chat yourself. Always execute the corresponding `atlas` Python CLI commands to run the specialized local agents.
3. **Automatic Workflow Execution**: When a user inputs a topic (e.g. "Write a book about X"), initiate the sequential workflow described in `CLAUDE.md` automatically using python script commands.
4. **Git Commits**: Let the Python coordinator perform automatic checkpoint git commits. If manual commits are required, use the formatting format: `[atlas] <action>` and do not use standard git add/commit without a prefix.
5. **Resume Offline**: If the python execution fails or is interrupted, you can resume it using:
   ```bash
   python -m atlas.cli.main continue-loop <BookName>
   ```
