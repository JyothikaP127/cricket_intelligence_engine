# Development Transcript Workflow

This project is a university course project. The professor requires the
development conversation with Claude Code to be preserved and submitted.

> **Updated in Phase 3:** the transcript is exported and converted **once, at the end of the
> entire project** (not after every session). Until then, keep working in the same conversation.

## Rules

1. **Use one Claude Code conversation for the whole project.** Resume the
   same conversation for each development sitting (for example with
   `claude --continue` or `claude --resume` from the project folder) rather
   than starting new ones.
2. **At the end of the project** (after the final phase and deployment), the
   project owner exports the conversation by typing:

   ```
   /export transcript.md
   ```

   (`/export` is a Claude Code command that only the user can run.)
3. Then ask Claude Code to convert `transcript.md` into a **standalone HTML
   page** that:
   - labels each user interaction **Turn 1, Turn 2, Turn 3, …**;
   - shows each response **directly below its turn** in a block that is
     **collapsed by default** and can be expanded/collapsed by clicking;
   - is a single self-contained `.html` file (inline CSS/JS, no external
     requests), so it opens in any browser **without Claude Code**.
4. Review both files for secrets (API keys, passwords, connection strings,
   tokens) before committing. Redact if necessary and note what was redacted.

## Where files go

| File | Location | Committed? |
|---|---|---|
| Raw export | `transcripts/transcript.md` | Yes, after secret review |
| HTML page | `transcripts/transcript.html` | Yes, after secret review |

Commit the transcript files separately from code changes.

## Checklist (end of project)

- [ ] All work committed and pushed.
- [ ] `/export transcript.md`
- [ ] Convert to HTML (Turn N labels, collapsible responses, standalone).
- [ ] Open the HTML in a browser and spot-check turns.
- [ ] Secret review of both files, then commit and push `transcripts/`.

Status: workflow documented. The transcript is exported once, at the end of the project.
