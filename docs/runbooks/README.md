# TubeForge runbooks: what to do when something goes wrong

Phase 16 (IMPLEMENTATION_ROADMAP). Each runbook has three parts: **what you see**, **why** it happens and **what to do**, step by step. Every button, page and message named here is the one in the app.

`setup` and `update` copy all of them into one file, `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides\TubeForge - What to do when something goes wrong.txt`, on the Admin PC.

Commands run in PowerShell, from the TubeForge folder:
```
cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
```

| # | When | Runbook |
|---|---|---|
| 1 | A channel shows **Needs sign-in** | [01-reauth.md](01-reauth.md) |
| 2 | **Waiting for quota** (YouTube's daily limit) | [02-quota.md](02-quota.md) |
| 3 | An upload shows **Failed**, **Refused** or **YouTube could not process it** | [03-failed-upload.md](03-failed-upload.md) |
| 4 | An AI provider reached its limit | [04-provider-limit.md](04-provider-limit.md) |
| 5 | The D: drive is nearly full | [05-disk-full.md](05-disk-full.md) |
| 6 | You need to stop everything now | [06-emergency-stop.md](06-emergency-stop.md) |
| 7 | You need your data back (restore) | [07-restore.md](07-restore.md) |

**Safety rules that never change:**
- TubeForge never makes a video public by itself.
- The Private-only switch stays on until 3 private test uploads are done.
- Auditors, approvals and Emergency Stop cannot be switched off.

When a runbook does not fix it, run `powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 doctor` and send the output.
