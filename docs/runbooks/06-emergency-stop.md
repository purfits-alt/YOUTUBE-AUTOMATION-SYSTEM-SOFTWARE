# 6. Stop everything now (Emergency Stop)

**When to use it**
- Something looks wrong and you want every automatic step to stop at once. For example: a video you did not expect is about to upload, an agent repeats itself, or you think someone else is using your PC.

**What to do**
1. Press the red **Emergency Stop** button in the top bar. Type a short reason and confirm.
2. The button turns into **STOPPED**, and a red line says "Emergency Stop is active — all automation is paused."
3. Every agent, render and upload pauses. Nothing is deleted, and nothing already on YouTube changes.
4. Look at what worried you:
   - **Audit & Security Center** shows who did what, and when.
   - **Upload Manager** shows uploads.
   - **Pipeline** shows each video's step.

**Smaller switches**
- **Stop uploads** (on the **Upload Manager**) stops only uploads and publish-time changes; videos are still made and wait there. Type a reason and confirm. A red line then says "Publishing kill switch is ON". To undo it, press **Let uploads run again**; TubeForge asks for your password.
- A kill switch on one AI agent or model stops only that one. It is on the **AI Agent Control Center** (agents) and the **Cost & Usage Manager** (models).

**To start again**
1. Press **STOPPED**, then **Clear Emergency Stop**. TubeForge asks for your password.
2. Paused work continues. An approved upload that did not start: **AI Video Studio › Upload now**.

**If the app itself does not respond:** run
```
powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 stop
```
This stops TubeForge completely. `start` starts it again.
