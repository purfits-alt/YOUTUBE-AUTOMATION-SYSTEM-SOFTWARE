# ADR-0056: A cancelled video can be reopened; cancelling stops its renders

**Status:** Accepted · **Date:** 2027-01-02 · **Deciders:** Owner ("Yes, build the Reopen button and stop renders", 2027-01-02)

## Context
- The owner cancelled a video ("Understanding RAG: Foundation Models and Vector Data Architecture") and wanted it back. WORKFLOW_STATE_MACHINE rule 5 made `CANCELLED` terminal, so there was no way back. Nothing of a cancelled video is deleted (its script, scenes, voice, renders and thumbnails stay in the database).
- The video's render kept running after the cancel: cancelling a project did not cancel its render jobs.

## Decision
- **Reopen (video projects only):** the owner's command `reopen` (button **Reopen this video** in Script Studio, on the video's page and in the **Cancelled videos** card, which lists the chosen channel's cancelled videos and names those of other channels) moves a `CANCELLED` video to `PAUSED`. **Resume** then continues at its stage. It needs `project.cancel` and the password within the last 5 minutes. It is audited like every transition and allowed during Emergency Stop (it only reaches PAUSED; nothing runs).
  - The stage comes from the video's history: the state it was cancelled from, or, if it was paused or failed then, the state before that. This also works for videos cancelled before this change.
  - From the final checks on (`QC_AUDIT`, `BLOCKED`, `READY_FOR_APPROVAL`, `APPROVED`), it comes back at `PACKAGING`: the final checks, the approval and the upload are done again. No approval carries over (the upload-package request expired when it was cancelled).
  - A video that went to YouTube (`UPLOADING` or later) cannot be reopened.
  - Only the owner can reopen. Agents, the orchestrator and the system cannot.
- **Cancelling stops renders:** entering `CANCELLED` cancels the video's unfinished render jobs. A running render stops after the current scene and keeps its finished scenes, so a reopened video reuses them. Finished renders are kept.

## Consequences
- `CANCELLED` stays terminal for every other machine, and for video projects except for this one owner command.
- The rules that never allow implicit privacy, agent publishing or skipped approvals are unchanged.
- Introduces no paid dependency ✔.
