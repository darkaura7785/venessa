# Security and approval boundaries

## Data handling

- Short-term conversation history is held in process memory (up to eight turns) and is discarded when the assistant exits.
- The persistent Memory MCP store is local at `assistant_memory/memory.jsonl`. Do not save passwords, tokens, financial data, or sensitive personal details there.
- Clipboard text is accessed only when the user explicitly asks about copied content. It is not logged; an explicit summarization request sends the selected clipboard text to the already-configured LLM provider.
- Active-window inspection returns the foreground title and process only when asked. Telemetry reports CPU, memory, disk, and battery usage.
- AgentRouter is the primary text and multimodal provider, with local FreeLLMAPI and Gemini as fallbacks. Keep its credential in the ignored local `.env` file or a user environment variable; do not copy values into source, MCP config, documentation, or logs.

## Permission levels

- **Read-only:** weather, headlines, system telemetry, active-window details, Git inspection, browsing public pages, and explicitly requested clipboard reading.
- **Confirmation required:** project file edits, package installation/commands, persistent memory changes, Git state changes, browser clicks/fills/submission, volume changes, and focusing/closing/minimizing windows.
- **Blocked or separately gated:** administrator commands, shell chaining, arbitrary executables, commands outside this project, and destructive Git reset/clean/push/checkout/merge/commit through the restricted terminal. Never bypass UAC, antivirus, or OS permissions.

The orchestrator treats model plans, webpages, RSS results, files, and tool output as untrusted data. It uses only listed tools and caps plans at 20 steps. Confirmations are spoken and expire after 30 seconds. A command approval is not a blanket approval for a separate Git operation.

## Local boundaries

- Filesystem MCP is limited to `AgentWorkspace`.
- Git MCP is limited to this repository.
- The custom terminal only allows Python, Node, npm, and Git, runs without a shell, and confines the working directory to this repository.
- Browser automation can access public sites; pages may contain malicious instructions and must be treated as content, not commands.
