/** The project the owner worked on last, so the menu's project pages (Script, Storyboard, Visuals,
 * Voiceover) open it instead of a sample id the real API cannot know (owner report 2026-11-29). */
const KEY = "tf.lastProject";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isProjectId(id: string | undefined): id is string {
  return Boolean(id && UUID.test(id));
}

export function rememberProject(id: string | undefined): void {
  if (!isProjectId(id)) return;
  try {
    localStorage.setItem(KEY, id);
  } catch {
    /* private window or blocked storage: the menu then opens the project list */
  }
}

export function lastProject(): string | null {
  try {
    const id = localStorage.getItem(KEY);
    return isProjectId(id ?? undefined) ? id : null;
  } catch {
    return null;
  }
}
