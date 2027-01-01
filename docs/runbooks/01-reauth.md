# 1. A channel shows "Needs sign-in"

**What you see**
- **Channel Manager:** the channel shows **Needs sign-in**.
- You get a notification about the sign-in.
- Uploads and analytics for that channel wait.

**Why**
- Google ended TubeForge's sign-in for that channel.
- In Google's "Testing" mode this happens about every 7 days. It also happens when you change your Google password or remove TubeForge's access in your Google account.

**What to do**
1. Open **Channel Onboarding** and choose the channel.
2. Press **Reconnect with Google**, pick the Google account that owns the channel, and allow every permission asked.
3. Back in **Channel Manager**, the channel shows connected again.
4. Uploads that waited start by themselves. On the **Upload Manager**, a step that says **needs your permission** gets a **Try the steps again** button: press it.

**If it comes back every 7 days:** move your Google app from "Testing" to "In production" (DEPLOYMENT_GUIDE §5). That is free; only the sign-in screen looks different.
