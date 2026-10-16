# Development Transcript Workflow

This project is a university course project. The professor requires the
development conversation with Claude Code to be preserved and submitted.

## Rules

1. **Use one Claude Code conversation for the whole project.** Resume the
   same conversation for each development sitting (for example with
   `claude --continue` or `claude --resume` from the project folder) rather
   than starting new ones.
2. **At the end of each development session**, export the conversation:

   ```
   /export transcript.md
   ```

3. Then ask Claude Code to convert `transcript.md` into a **standalone HTML
   page** that:
   - labels each user interaction **Turn 1, Turn 2, Turn 3, …**;
   - shows each response **directly below its turn** in a block that is
     **collapsed by default** and can be expanded/collapsed by clicking;
   - is a single self-contained `.html` file (inline CSS/JS, no external
     requests), so it opens in any browser **without Claude Code**.
4. Review the HTML for secrets (API keys, passwords, connection strings)
   before committing. Redact if necessary.

## Where files go

| File | Location | Committed? |
|---|---|---|
| Raw export | `transcripts/transcript.md` (or dated, e.g. `transcripts/2026-10-16-transcript.md`) | Yes, after secret review |
| HTML page | `transcripts/transcript.html` | Yes, after secret review |

Dated copies avoid overwriting earlier exports; since the conversation is
continuous, the latest export contains all earlier turns.

## Checklist (end of session)

- [ ] Work committed (or clearly noted as uncommitted).
- [ ] `/export transcript.md`
- [ ] Convert to HTML (Turn N labels, collapsible responses, standalone).
- [ ] Open the HTML in a browser and spot-check turns.
- [ ] Secret review, then commit `transcripts/`.

Status: workflow documented in Phase 1. No transcript has been exported yet.
