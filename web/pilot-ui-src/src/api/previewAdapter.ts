import type { DiagnosticItem, FeatureKey, PilotApi, PilotMessage, PilotPerson, PilotSnapshot, PilotUpdate, Reaction } from "./pilotContract";

const previewPeople: PilotPerson[] = [
  { id: "operator-mira", displayName: "Mira Chen", handle: "mira.chen", presence: "online", role: "Pilot operator", note: "Sample preview profile" },
  { id: "operator-jules", displayName: "Jules Park", handle: "jules.park", presence: "idle", role: "Flight systems", note: "Sample preview profile" },
  { id: "operator-robin", displayName: "Robin Vale", handle: "robin.vale", presence: "offline", role: "Yuki owner", note: "Sample preview profile" },
];

const seedMessages: PilotMessage[] = [
  {
    id: "sample-1", authorId: "yuki", authorName: "Yuki", authorKind: "yuki", createdAt: "10:31 AM",
    content: "Pilot interface is ready. This conversation is sample preview content; no bot is connected in this workspace.",
    reactions: [{ emoji: "👋", count: 2, reacted: false }, { emoji: "✨", count: 1, reacted: true }],
  },
  {
    id: "sample-2", authorId: "operator-mira", authorName: "Mira Chen", authorKind: "operator", createdAt: "10:32 AM",
    content: "I can review Flight Systems and the GIF controls here. The status labels make it clear this isn't a live session.",
    reactions: [],
  },
  {
    id: "sample-3", authorId: "yuki", authorName: "Yuki", authorKind: "yuki", createdAt: "10:33 AM",
    content: "Exactly. Connect the verified /pilot handlers to enable live history, permissions, and control actions.",
    reactions: [{ emoji: "👍", count: 1, reacted: false }],
  },
];

const initialDiagnostics: DiagnosticItem[] = [
  { label: "Pilot API", status: "unavailable", detail: "No backend adapter is connected in this preview." },
  { label: "Authentication", status: "unavailable", detail: "Live session and ownership have not been verified." },
  { label: "Message polling", status: "unavailable", detail: "Live history and newest-message polling are not active." },
  { label: "Owner lease", status: "unavailable", detail: "Takeover availability is unknown until the backend is connected." },
];

const sampleNotifications = [
  { id: "notice-1", title: "Preview is ready", detail: "Sample-only workspace · no bot is connected", createdAt: "Just now", read: false, kind: "system" as const },
  { id: "notice-2", title: "Connect the Pilot adapter", detail: "Map the existing handlers before enabling live control", createdAt: "Today", read: false, kind: "lease" as const },
];

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

/** A local-only adapter. Every mutation stays inside this in-memory preview instance. */
export function createPreviewAdapter(): PilotApi {
  const conversations = new Map<string, PilotMessage[]>([["yuki-pilot", clone(seedMessages)]]);
  let snapshot: PilotSnapshot = {
    mode: "preview",
    connection: "unavailable",
    conversationId: "yuki-pilot",
    messages: clone(seedMessages),
    typingUsers: [],
    people: clone(previewPeople),
    features: { thinkingGif: true, searchingGif: false },
    notificationsEnabled: true,
    notifications: clone(sampleNotifications),
    lease: { state: "permission-denied", owner: null, expiresAt: null },
    diagnostics: clone(initialDiagnostics),
  };
  const commitMessages = (conversationId: string, messages: PilotMessage[]) => {
    conversations.set(conversationId, messages);
    if (snapshot.conversationId === conversationId) snapshot.messages = clone(messages);
  };
  const findMessage = (messageId: string) => {
    for (const [conversationId, messages] of conversations) {
      const message = messages.find((entry) => entry.id === messageId);
      if (message) return { conversationId, messages, message };
    }
    return undefined;
  };

  return {
    async getSnapshot() { return clone(snapshot); },
    subscribeToUpdates(_conversationId: string, _onUpdate: (update: PilotUpdate) => void, _signal?: AbortSignal) {
      // The standalone preview never pretends to poll a live API.
      return () => undefined;
    },
    async listPeople(query) {
      const q = query.trim().toLowerCase();
      return clone(snapshot.people.filter((person) => !q || `${person.displayName} ${person.handle} ${person.role}`.toLowerCase().includes(q)));
    },
    async openExistingDirectMessage(channelId, name) {
      const messages = clone(conversations.get(channelId) ?? []);
      conversations.set(channelId, messages);
      snapshot = { ...snapshot, conversationId: channelId, conversationName: name, messages, typingUsers: [] };
      return { conversationId: channelId, conversationName: name, messages };
    },
    async openDirectMessage(personId) {
      const conversationId = `preview-dm:${personId}`;
      if (!conversations.has(conversationId)) conversations.set(conversationId, []);
      const messages = clone(conversations.get(conversationId) ?? []);
      snapshot = { ...snapshot, conversationId, messages, typingUsers: [] };
      return { conversationId, messages };
    },
    async selectChannel(channel) {
      const messages = clone(conversations.get(channel.id) ?? []);
      conversations.set(channel.id, messages);
      snapshot = { ...snapshot, conversationId: channel.id, conversationName: channel.name, messages, typingUsers: [] };
      return { conversationId: channel.id, conversationName: channel.name, messages };
    },
    async sendMessage(conversationId, content, attachment) {
      const message: PilotMessage = {
        id: `preview-${Date.now()}-${Math.random().toString(16).slice(2, 7)}`,
        authorId: "preview-operator", authorName: "You", authorKind: "operator",
        createdAt: new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }),
        content, reactions: [], ...(attachment ? { attachment: clone(attachment) } : {}),
      };
      commitMessages(conversationId, [...(conversations.get(conversationId) ?? []), message]);
      return clone(message);
    },
    async editYukiMessage(messageId, content) {
      const found = findMessage(messageId);
      if (!found || found.message.authorKind !== "yuki") throw new Error("Only Yuki-authored messages can be edited in this preview.");
      found.message.content = content;
      found.message.edited = true;
      commitMessages(found.conversationId, found.messages);
      return clone(found.message);
    },
    async deleteYukiMessage(messageId) {
      const found = findMessage(messageId);
      if (!found || found.message.authorKind !== "yuki") throw new Error("Only Yuki-authored messages can be deleted in this preview.");
      found.message.deleted = true;
      found.message.content = "This message was deleted in the local preview.";
      found.message.attachment = undefined;
      found.message.reactions = [];
      commitMessages(found.conversationId, found.messages);
    },
    async addReaction(messageId, emoji) {
      const found = findMessage(messageId);
      if (!found) throw new Error("Message not found in this preview.");
      const existing = found.message.reactions.find((reaction) => reaction.emoji === emoji);
      if (existing) {
        if (existing.reacted) { existing.count -= 1; existing.reacted = false; }
        else { existing.count += 1; existing.reacted = true; }
        if (existing.count <= 0) found.message.reactions = found.message.reactions.filter((reaction) => reaction.emoji !== emoji);
      } else {
        found.message.reactions.push({ emoji, count: 1, reacted: true });
      }
      commitMessages(found.conversationId, found.messages);
      return clone(found.message.reactions as Reaction[]);
    },
    async setFeatureEnabled(feature: FeatureKey, enabled) { snapshot.features[feature] = enabled; },
    async setNotificationsEnabled(enabled) { snapshot.notificationsEnabled = enabled; },
    async markNotificationRead(notificationId) {
      const item = snapshot.notifications.find((notification) => notification.id === notificationId);
      if (item) item.read = true;
    },
    async requestTakeover() { return clone(snapshot.lease); },
    async releaseTakeover() { return clone(snapshot.lease); },
    async getDiagnostics() { return clone(snapshot.diagnostics); },
  };
}
