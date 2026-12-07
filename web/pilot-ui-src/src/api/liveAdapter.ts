import type {
  DiagnosticItem, FeatureKey, PilotApi, PilotMessage, PilotPerson, PilotSnapshot, PilotDirectMessage,
  PilotUpdate, Reaction, PilotChannel, PilotGuild,
} from "./pilotContract";

let csrfToken = "";
const messageChannels = new Map<string, string>();
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (!(["GET", "HEAD"].includes(method))) {
    if (!csrfToken) throw new Error("Pilot session verification is missing. Sign in again.");
    headers.set("X-Pilot-CSRF", csrfToken);
  }
  const response = await fetch(path, { ...init, method, headers, credentials: "same-origin", cache: "no-store" });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof data?.error === "string" ? data.error : response.status === 401 ? "Pilot login required" : `Pilot request failed (${response.status})`;
    if (response.status === 401) { csrfToken = ""; }
    throw new Error(message);
  }
  return data as T;
}

export async function loginPilot(password: string): Promise<void> {
  const response = await fetch("/pilot/api/login", {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ password }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || typeof data.csrf !== "string") throw new Error(data.error || "Pilot login failed");
  csrfToken = data.csrf;
}

export async function restorePilotSession(): Promise<boolean> {
  try {
    const status = await request<{ csrf?: string }>("/pilot/api/status");
    if (typeof status.csrf !== "string" || !status.csrf) return false;
    csrfToken = status.csrf;
    return true;
  } catch { return false; }
}

export async function logoutPilot(): Promise<void> {
  await request<{ ok: boolean }>("/pilot/api/logout", { method: "POST", body: "{}" });
  csrfToken = "";
}

interface RawMessage {
  id: string; content: string;
  author: { id: string; name: string; avatar?: string; bot?: boolean; is_yuki?: boolean };
  created_at: string; edited_at?: string | null;
  attachments?: { url: string; name: string; content_type?: string; size: number }[];
  reactions?: { emoji: string; count: number }[];
}
interface RawChannel { id: string; name: string; type: string; category_id?: string | null; position?: number }
interface RawCategory { id: string; name: string; position: number }
interface RawGuild { id: string; name: string; icon?: string | null; channels: number }

function mapMessage(raw: RawMessage, channelId: string): PilotMessage {
  messageChannels.set(raw.id, channelId);
  const attachment = raw.attachments?.[0];
  return {
    id: raw.id, authorId: raw.author.id, authorName: raw.author.name, avatarUrl: raw.author.avatar,
    authorKind: raw.author.is_yuki ? "yuki" : raw.author.bot ? "system" : "operator",
    createdAt: new Date(raw.created_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }),
    content: raw.content || (attachment ? attachment.name : ""), edited: Boolean(raw.edited_at),
    ...(attachment ? { attachment: { id: attachment.url, name: attachment.name, size: attachment.size, mimeType: attachment.content_type || "application/octet-stream" } } : {}),
    reactions: (raw.reactions || []).map((r) => ({ emoji: r.emoji, count: r.count, reacted: false })),
  };
}

async function getChannelMessages(channelId: string): Promise<PilotMessage[]> {
  const data = await request<{ messages: RawMessage[] }>(`/pilot/api/channels/${encodeURIComponent(channelId)}/messages?limit=60`);
  return data.messages.map((message) => mapMessage(message, channelId));
}

async function loadDirectory(query: string, signal?: AbortSignal): Promise<PilotPerson[]> {
  const data = await request<{ people: { id: string; name: string; username: string; avatar?: string; guilds?: string[]; guild_ids?: string[]; roles_by_guild?: Record<string, { name: string; position: number }> }[] }>(`/pilot/api/people?q=${encodeURIComponent(query)}`, { signal });
  return data.people.map((person) => ({
    id: person.id, displayName: person.name, handle: person.username, avatarUrl: person.avatar,
    presence: "unknown", role: "Member", guildIds: person.guild_ids || [], guilds: person.guilds || [], rolesByGuild: person.roles_by_guild || {},
    note: "Discord member shared with Yuki",
  }));
}

export function createLiveAdapter(): PilotApi {
  let heartbeatTimer: number | undefined;
  const ensureHeartbeat = () => {
    if (heartbeatTimer) return;
    heartbeatTimer = window.setInterval(() => {
      void request<{ active: boolean }>("/pilot/api/heartbeat", { method: "POST", body: "{}" }).catch(() => {
        if (heartbeatTimer) window.clearInterval(heartbeatTimer);
        heartbeatTimer = undefined;
      });
    }, 5000);
  };
  return {
    async getSnapshot(signal) {
      const status = await request<{ active: boolean; owned: boolean; bot_ready: boolean }>("/pilot/api/status", { signal });
      if (status.owned) ensureHeartbeat();
      const [guildData, indicatorData, notificationData, diagnosticsData] = await Promise.all([
        request<{ guilds: RawGuild[] }>("/pilot/api/guilds", { signal }),
        request<{ indicators: { thinking: boolean; searching_web: boolean } }>("/pilot/api/indicators", { signal }),
        request<{ notifications: { id: string; guild: string; channel: string; author: { name: string }; content: string; created_at: string }[] }>("/pilot/api/notifications", { signal }),
        request<Record<string, unknown>>("/pilot/api/diagnostics", { signal }),
      ]);
      const guilds: PilotGuild[] = guildData.guilds.map((g) => ({ id: g.id, name: g.name, icon: g.icon || undefined }));
      const channelResults = await Promise.all(guilds.map(async (guild) => {
        try {
          const result = await request<{ channels: RawChannel[]; categories?: RawCategory[] }>(`/pilot/api/guilds/${encodeURIComponent(guild.id)}/channels`, { signal });
          const categoryNames = new Map((result.categories || []).map((category) => [category.id, category.name]));
          return result.channels.map((c) => ({ id: c.id, name: c.name, type: c.type, guildId: guild.id, categoryName: c.category_id ? categoryNames.get(c.category_id) : undefined, position: c.position } as PilotChannel));
        } catch { return []; }
      }));
      const channels = channelResults.flat();
      const defaultChannel = channels[0];
      const dms = await request<{ dms: { id: string; name: string; avatar?: string; type: string }[] }>("/pilot/api/dms", { signal }).catch(() => ({ dms: [] }));
      const directMessages: PilotDirectMessage[] = dms.dms.map((dm) => ({ id: dm.id, name: dm.name, avatarUrl: dm.avatar, type: dm.type === "group" ? "group" : "dm" }));
      const conversationId = defaultChannel?.id || directMessages[0]?.id || "";
      let messages: PilotMessage[] = [];
      let historyError = false;
      if (conversationId) {
        try { messages = await getChannelMessages(conversationId); }
        catch { historyError = true; }
      }
      const notifications = notificationData.notifications.map((n) => ({
        id: n.id, title: `${n.author?.name || "Discord activity"} · ${n.guild}`,
        detail: `#${n.channel}: ${n.content}`, createdAt: new Date(n.created_at).toLocaleString(), read: false, kind: "message" as const,
      }));
      const diagnostics: DiagnosticItem[] = [
        { label: "Discord bot", status: status.bot_ready ? "ok" : "warning", detail: status.bot_ready ? "Gateway connected" : "Bot is not ready" },
        { label: "Pilot session", status: "ok", detail: "Authenticated session cookie accepted" },
        { label: "Server discovery", status: guilds.length ? "ok" : "warning", detail: `${guilds.length} servers visible` },
        { label: "Message history", status: conversationId && !historyError ? "ok" : "warning", detail: historyError ? "History access denied or unavailable in the default channel; choose another channel" : conversationId ? "History endpoint responding" : "No accessible text channel or DM" },
        { label: "Runtime diagnostics", status: "ok", detail: `Latency ${String(diagnosticsData.latency_ms ?? "unknown")} ms · ${String(diagnosticsData.errors ?? 0)} errors` },
      ];
      const leaseState = status.owned ? "held-by-you" : status.active ? "held-by-another" : "available";
      return {
        mode: "live", connection: status.bot_ready ? "connected" : "unavailable", conversationId,
        conversationName: defaultChannel?.name || directMessages[0]?.name || "No conversation",
        defaultChannelId: defaultChannel?.id || "", messages, typingUsers: [], people: [], guilds, channels, directMessages,
        features: { thinkingGif: Boolean(indicatorData.indicators.thinking), searchingGif: Boolean(indicatorData.indicators.searching_web) },
        notificationsEnabled: true, notifications, lease: { state: leaseState, owner: status.active && !status.owned ? "Another operator" : null, expiresAt: null }, diagnostics,
      } as PilotSnapshot;
    },
    subscribeToUpdates(conversationId, onUpdate, signal) {
      let lastMessageId = "";
      let lastNotificationId = "";
      let messageCache: PilotMessage[] = [];
      let notificationCache: PilotSnapshot["notifications"] = [];
      let running = false;
      let initialized = false;
      const poll = async () => {
        if (running || signal?.aborted || !initialized) return;
        running = true;
        try {
          const [messages, typing, notifications, status, indicators] = await Promise.all([
            request<{ messages: RawMessage[] }>(`/pilot/api/channels/${encodeURIComponent(conversationId)}/messages?limit=60${lastMessageId ? `&after=${encodeURIComponent(lastMessageId)}` : ""}`, { signal }),
            request<{ users: { name: string }[] }>(`/pilot/api/typing?channel_id=${encodeURIComponent(conversationId)}`, { signal }),
            request<{ notifications: { id: string; guild: string; channel: string; author: { name: string }; content: string; created_at: string }[] }>(`/pilot/api/notifications?after=${encodeURIComponent(lastNotificationId)}`, { signal }),
            request<{ active: boolean; owned: boolean; bot_ready: boolean }>("/pilot/api/status", { signal }),
            request<{ indicators: { thinking: boolean; searching_web: boolean } }>("/pilot/api/indicators", { signal }),
          ]);
          const newMessages = messages.messages.map((m) => mapMessage(m, conversationId));
          if (newMessages.length) {
            lastMessageId = newMessages[newMessages.length - 1].id;
            messageCache = [...messageCache, ...newMessages].slice(-100);
          }
          const newNotifications = notifications.notifications.map((n) => ({
            id: n.id, title: `${n.author?.name || "Discord activity"} · ${n.guild}`,
            detail: `#${n.channel}: ${n.content}`, createdAt: new Date(n.created_at).toLocaleString(), read: false, kind: "message" as const,
          }));
          if (newNotifications.length) {
            lastNotificationId = newNotifications[newNotifications.length - 1].id;
            notificationCache = [...notificationCache, ...newNotifications].slice(-80);
          }
          onUpdate({
            ...(newMessages.length ? { messages: messageCache } : {}),
            typingUsers: typing.users.map((u) => u.name),
            ...(newNotifications.length ? { notifications: notificationCache } : {}),
            connection: status.bot_ready ? "connected" : "unavailable",
            lease: { state: status.owned ? "held-by-you" : status.active ? "held-by-another" : "available", owner: status.active && !status.owned ? "Another operator" : null, expiresAt: null },
            features: { thinkingGif: indicators.indicators.thinking, searchingGif: indicators.indicators.searching_web },
          });
        } catch (error) {
          if (!signal?.aborted) onUpdate({ connection: "reconnecting" });
        } finally { running = false; }
      };
      void (async () => {
        try {
          messageCache = await getChannelMessages(conversationId);
          lastMessageId = messageCache[messageCache.length - 1]?.id || "";
          const existing = await request<{ notifications: { id: string; guild: string; channel: string; author: { name: string }; content: string; created_at: string }[] }>("/pilot/api/notifications", { signal });
          notificationCache = existing.notifications.map((n) => ({
            id: n.id, title: `${n.author?.name || "Discord activity"} · ${n.guild}`,
            detail: `#${n.channel}: ${n.content}`, createdAt: new Date(n.created_at).toLocaleString(), read: false, kind: "message" as const,
          }));
          lastNotificationId = existing.notifications[existing.notifications.length - 1]?.id || "";
          initialized = true;
          await poll();
        } catch { if (!signal?.aborted) onUpdate({ connection: "reconnecting" }); }
      })();
      const timer = window.setInterval(() => void poll(), 3000);
      return () => window.clearInterval(timer);
    },
    listPeople: loadDirectory,
    async openDirectMessage(personId) {
      const result = await request<{ id: string }>("/pilot/api/dms/open", { method: "POST", body: JSON.stringify({ user_id: personId }) });
      const messages = await getChannelMessages(result.id);
      return { conversationId: result.id, messages };
    },
    async openExistingDirectMessage(channelId, name) {
      const messages = await getChannelMessages(channelId);
      return { conversationId: channelId, conversationName: name, messages };
    },
    async sendMessage(conversationId, content, attachment) {
      if (attachment) throw new Error("File uploads are not supported by the current Pilot API.");
      const sent = await request<{ ok: boolean; message_id: string }>("/pilot/api/send", { method: "POST", body: JSON.stringify({ channel_id: conversationId, content }) });
      const messages = await getChannelMessages(conversationId);
      const confirmed = messages.find((message) => message.id === sent.message_id);
      if (!confirmed) throw new Error("Message was sent, but the confirmed message could not be reloaded.");
      return confirmed;
    },
    async editYukiMessage(messageId, content) {
      const channelId = messageChannels.get(messageId);
      if (!channelId) throw new Error("Message channel is unknown. Refresh history and try again.");
      await request("/pilot/api/message-action", { method: "POST", body: JSON.stringify({ channel_id: channelId, message_id: messageId, action: "edit", content }) });
      const messages = await getChannelMessages(channelId);
      const updated = messages.find((m) => m.id === messageId);
      if (!updated) throw new Error("Edited message could not be reloaded.");
      return updated;
    },
    async deleteYukiMessage(messageId) {
      const channelId = messageChannels.get(messageId);
      if (!channelId) throw new Error("Message channel is unknown. Refresh history and try again.");
      await request("/pilot/api/message-action", { method: "POST", body: JSON.stringify({ channel_id: channelId, message_id: messageId, action: "delete" }) });
    },
    async addReaction(messageId, emoji) {
      const channelId = messageChannels.get(messageId);
      if (!channelId) throw new Error("Message channel is unknown. Refresh history and try again.");
      await request("/pilot/api/message-action", { method: "POST", body: JSON.stringify({ channel_id: channelId, message_id: messageId, action: "react", emoji }) });
      const message = (await getChannelMessages(channelId)).find((m) => m.id === messageId);
      return message?.reactions || [];
    },
    async setFeatureEnabled(feature: FeatureKey, enabled: boolean) {
      const key = feature === "thinkingGif" ? "thinking" : "searching_web";
      await request("/pilot/api/indicator", { method: "POST", body: JSON.stringify({ key, enabled }) });
    },
    async setNotificationsEnabled() { throw new Error("Notification preferences are not exposed by the current Pilot API."); },
    async markNotificationRead() { throw new Error("Notification read acknowledgements are not exposed by the current Pilot API."); },
    async requestTakeover() {
      await request("/pilot/api/start", { method: "POST", body: "{}" });
      ensureHeartbeat();
      return { state: "held-by-you", owner: "You", expiresAt: null };
    },
    async releaseTakeover() {
      if (heartbeatTimer) window.clearInterval(heartbeatTimer);
      heartbeatTimer = undefined;
      await request("/pilot/api/stop", { method: "POST", body: "{}" });
      const status = await request<{ active: boolean; owned: boolean }>("/pilot/api/status");
      return { state: status.owned ? "held-by-you" : status.active ? "held-by-another" : "available", owner: status.active && !status.owned ? "Another operator" : null, expiresAt: null };
    },
    async getDiagnostics() {
      const data = await request<Record<string, unknown>>("/pilot/api/diagnostics");
      return [
        { label: "Bot ready", status: data.ready ? "ok" : "warning", detail: String(data.ready) },
        { label: "Gateway latency", status: typeof data.latency_ms === "number" ? "ok" : "warning", detail: `${String(data.latency_ms ?? "unknown")} ms` },
        { label: "Guilds", status: "ok", detail: String(data.guilds ?? 0) },
        { label: "Replies", status: "ok", detail: String(data.replies ?? 0) },
        { label: "Errors", status: Number(data.errors) > 0 ? "warning" : "ok", detail: String(data.errors ?? 0) },
        { label: "Pilot lease", status: data.pilot_active ? "warning" : "ok", detail: data.pilot_active ? "Active" : "Normal automation" },
      ] as DiagnosticItem[];
    },
    async selectChannel(channel: PilotChannel) {
      const messages = await getChannelMessages(channel.id);
      return { conversationId: channel.id, conversationName: channel.name, messages };
    },
  };
}
