# 3. An upload failed

**What you see** on the **Upload Manager**, one of these:
- **Failed**: the upload stopped, for example because the internet dropped for too long.
- **Refused**: a safety check stopped it before anything was sent. The reason is written under it.
- **YouTube could not process it**: YouTube received the file but rejected it.
- Or a step after the upload (thumbnail, captions, playlist) shows **failed** or **needs your permission**.

**Why and what to do**
1. **Failed:** check your internet. Then open the project in **AI Video Studio** and press **Upload now**. TubeForge first looks on the channel for the same video, so it is never uploaded twice.
2. **Refused:** read the reason. It is usually one of these:
   - the channel **Needs sign-in**: runbook 1
   - **Waiting for quota**: runbook 2
   - **Emergency Stop** is on, or uploads were stopped with **Stop uploads** (a red line at the top of every page says so): runbook 6
   - the approval has expired, or the video changed after approval: approve it again in the **Owner Approval Center**

   Then press **Upload now**.
3. **YouTube could not process it:** open **Open in YouTube Studio** to read YouTube's reason. Usually the file is damaged or too long for the channel. In **AI Video Studio**, press **Render the final again**, let the quality check pass, approve it again, then **Upload now**.
4. **A step after the upload failed or needs your permission:**
   - If it needs permission, renew the channel connection (runbook 1).
   - Then press **Try the steps again**. The video itself is not uploaded again.

Every refusal is also in **Audit & Security Center** with the time and the reason.
