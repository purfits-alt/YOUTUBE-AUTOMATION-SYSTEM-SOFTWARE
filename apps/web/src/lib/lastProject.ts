/** The project the owner worked on last **per channel**, so the menu's project pages (Script,
 * Storyboard, Visuals, Voiceover) open the chosen channel's project, never another channel's
 * (owner reports 2026-11-29 and 2026-12-01). */
const KEY = "tf.lastProject";
const BY_CHANNEL = "tf.lastProjectByChannel";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isProjectId(id: string | undefined | null): id is string {
  return Boolean(id && UUID.test(id));
}

function readMap(): Record<string, string> {
  try {
    const raw = JSON.parse(localStorage.getItem(BY_CHANNEL) ?? "{}") as unknown;
    return raw && typeof raw === "object" ? (raw as Record<string, string>) : {};
  } catch {
    return {};
  }
}

export function rememberProject(id: string | undefined, channelId?: string): void {
  if (!isProjectId(id)) return;
  try {
    localStorage.setItem(KEY, id);
    if (channelId) localStorage.setItem(BY_CHANNEL, JSON.stringify({ ...readMap(), [channelId]: id }));
  } catch {
    /* private window or blocked storage: the menu then asks you to choose a project */
  }
}

/** The last project of this channel (with a channel), else the last project overall. */
export function lastProject(channelId?: string): string | null {
  try {
    const id = channelId ? readMap()[channelId] : localStorage.getItem(KEY);
    return isProjectId(id) ? id : null;
  } catch {
    return null;
  }
}
