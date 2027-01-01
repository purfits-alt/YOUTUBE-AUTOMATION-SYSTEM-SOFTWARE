# 5. The D: drive is nearly full

**What you see**
- Windows warns about low disk space on D:, or renders and backups fail with a "no space" message.

**Why**
- Finished videos, renders, pictures and backups all live under `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\data`.
- Every render of a video is kept until you delete it.

**What to do** (the safest first)
1. **Old renders:** open **Render Manager** and press **Delete** on renders you no longer need. The video you chose as final, a preview waiting for review and running renders are always kept.
2. **Old backups:** **Settings & Integrations › Backups › Old backups** › **Keep** › **Only the newest** 5, then **Save**. Older backups and their extra copies are removed; the newest one and the newest tested one always stay.
3. **Published videos:** copy `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\data\media` to an external drive first. After that, delete the renders of videos that are already on YouTube (step 1).
4. **Windows:** Settings › System › Storage › Temporary files, and empty the Recycle Bin.
5. Keep at least 20 GB free on D:. **Audit & Security › Weekly health** shows the free space, and the Monday notification warns when it is under 20 GB. A 10-minute render needs a few GB while it works.

Never delete the `pgdata` folder or the `backups` folder by hand.
