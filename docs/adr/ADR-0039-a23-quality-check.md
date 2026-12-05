# ADR-0039: A23 quality check — one measuring pass, intended stills and pauses, sound fixes stay in RENDERING

**Status:** Accepted · **Date:** 2026-12-05 · **Deciders:** Owner ("go ahead with step C"), TubeForge · **Relates to:** VIDEO_PRODUCTION_SPEC §8, AUDIT_AND_POLICY_SPEC §2.4 and §5, WORKFLOW_STATE_MACHINE §3–§4, ADR-0038

## Context
Phase 9 step C adds the quality check of every final video (A23). The spec gives the checks and thresholds, but four points needed a decision:
- how to tell a planned still picture or pause from a defect;
- how much true-peak overshoot to allow after AAC encoding;
- where the auditor ends and the production side begins;
- what the "auto-fixable" loop should do when the cut itself has not changed.

## Decision
1. **One pass.** One ffprobe call and one FFmpeg decode with `blackdetect`, `freezedetect`, `silencedetect` and `ebur128=peak=true`, using the spec's settings. A 10-minute video is decoded once more, not four times.
2. **Intended stills** are pictures shown without motion in the cut. **Intended pauses** are stretches with neither narration nor music. Only the part of a frozen or silent run outside them counts toward the 3-s limits. A black run is never intended: fade-through-black transitions last at most 1 s.
3. **True peak:** the mix is limited to −1 dBTP. The check allows +0.5 dB on top, because AAC encoding can overshoot slightly. A higher peak is `TRUE_PEAK_HIGH`, which is auto-fixable.
4. **Independence (AUDIT_AND_POLICY_SPEC §5):** the auditor (`tubeforge_auditors.a23_quality`) only measures, writes `audit_reports` and `agent_runs`, and passes or fails the render job. It imports nothing from the production agents. The production side (`tubeforge_agents.rendering.after_quality_check`, job `render.after_qc`) decides what the project does next.
5. **Sound fixes stay in RENDERING.** When only loudness, true peak or A/V drift is wrong, a new final render of the same cut is queued with `fix`. It reuses the finished scenes, measures and normalises the encoded sound once more, and joins sound and picture again. This happens at most 2 times per cut, and then the project fails and the owner is notified.

   Going back to `ASSEMBLY`, as the original diagram drew it, would ask the owner to approve an unchanged cut again. The `qc_failed_fixable` edge (`RENDERING → ASSEMBLY`) stays for the caption-track fix in Phase 10.
6. **Every WARNING or CRITICAL finding blocks the render.** CRITICAL findings are never overridable:
   - a corrupt file;
   - no sound or the wrong streams;
   - a Short that is too long or the wrong shape.

   The owner's override of a WARNING (reason ≥ 20 characters, `audit_overrides`) comes with the Video Studio in step D.

## Consequences
- Free: FFmpeg filters only. Introduces no paid dependency ✔.
- A/V sync is measured from where the streams start and end. Drift per narration onset and caption timing wait for word alignment (A20, Phase 10); until then the report says so in an INFO finding.
- Until step D, a final with a black, frozen or silent stretch fails the project, and the owner sees the findings in the notification.
