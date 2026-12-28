import { t } from "../i18n";
import { useSelectedChannel } from "../lib/channel";
import { useChannels } from "../lib/useBackend";

/**
 * The channel a page shows (owner request 2026-12-28): every channel page follows the channel picked
 * in the top bar. Returns its id (undefined before any channel exists) and its name.
 */
export function usePickedChannel(): { channelId: string | undefined; name: string | undefined } {
  const { channelId } = useSelectedChannel();
  const channels = useChannels();
  const name = channels.data?.items.find((c) => c.id === channelId)?.name;
  return { channelId, name };
}

/** One line under the page title: which channel the page is showing, and where to change it. */
export function ChannelScopeNote() {
  const { name } = usePickedChannel();
  if (!name) return null;
  return (
    <p className="text-sm text-muted" data-testid="channel-scope">
      {t("channelScope.showing", { name })}
    </p>
  );
}
