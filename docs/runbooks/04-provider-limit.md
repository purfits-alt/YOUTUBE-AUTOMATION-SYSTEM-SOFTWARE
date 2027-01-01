# 4. An AI provider reached its limit

**What you see**
- A notification: "<provider> reached its daily (or per-minute) limit. TubeForge uses the next provider in the chain".
- Or a step shows **Waiting for quota** because every provider is at its limit.

**Why**
- Each free AI service (Gemini, Groq, and others) allows only so many requests per day or minute.
- TubeForge counts every request. It never goes over a limit and never switches to a paid plan.

**What to do**
1. Usually nothing. The next free provider answers, or the step waits until the earliest reset and continues by itself.
2. To see what was used, open **Cost & Usage Manager**. Every provider shows **Requests today** against its limit, and when it resets.
3. If a limit shown there is lower than the one in the provider's own console, enter the real numbers and press save (**Limits saved.**).
4. To have more free capacity, switch on another free provider on the same page with its free key. Local models (**On this PC (Ollama)**) have no limit.
5. Paid providers stay off. Turning one on takes two deliberate steps and a monthly cap; TubeForge never does it for you.
