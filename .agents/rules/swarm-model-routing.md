# Swarm & Subagent Model Routing Policy (`Hydrogen + Neon` Primary)

1. **Routine & Daily Execution (`gemini-4-hydrogen-*`)**:
   - Assign routine production, CTA splices, Colab job dispatching, Studio CDP uploads/slot swaps, independent QA checks, pipeline runs, and swarm coordination to **`gemini-4-hydrogen-high`** (or `gemini-4-hydrogen-medium`).
2. **Hard Problems & Deep Research (`gemini-4-neon-*`)**:
   - Reserve **`gemini-4-neon-high`** (or `gemini-4-neon-xhigh`) for complex engineering diagnostics, deep forensic audits, architectural design, and demanding V14 War-Room visual remasters.
3. **Claude Conservation (`claude-sonnet-5-5-*` / `claude-opus-5-5-*`)**:
   - Claude quota is scarce and strictly reserved for brief, low-token second-opinion consultations when explicitly helpful.
   - **NEVER** pin continuous workers, render loops, QA loops, or heavy multi-tool workflows onto Claude, and **NEVER** self-switch (`swarm{action:"model"}`) onto `claude-*` when encountering a temporary Gemini `429 RESOURCE_EXHAUSTED` error — instead arm a short `schedule(DurationSeconds=90, TimerCondition="any")` backoff and stay on `Hydrogen` or `Neon`.
4. **Retired Families**: Do **not** spawn `carbon` or `argon` workers unless explicitly requested by the user.
