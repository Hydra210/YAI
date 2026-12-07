export type FeatureKey = "thinkingGif" | "searchingGif";
export type ConnectionState = "connected" | "connecting" | "unavailable" | "reconnecting" | "permission-denied";
export type LeaseState = "available" | "held-by-you" | "held-by-another" | "permission-denied";

export interface Attachment {
  id: string;
  name: string;
  size: number;
  mimeType: string;
}

export interface Reaction {
  emoji: string;
  count: number;
  reacted: boolean;
}

export interface PilotMessage {
  id: string;
  authorId: string;
  authorName: string;
  avatarUrl?: string;
  authorKind: "yuki" | "operator" | "system";
  createdAt: string;
  content: string;
  edited?: boolean;
  deleted?: boolean;
  attachment?: Attachment;
  reactions: Reaction[];
}

export interface PilotPerson {
  id: string;
  displayName: string;
  handle: string;
  avatarUrl?: string;
  presence: "online" | "idle" | "offline" | "unknown";
  role: string;
  guildIds?: string[];
  guilds?: string[];
  rolesByGuild?: Record<string, { name: string; position: number }>;
  note?: string;
}

export interface PilotNotification {
  id: string;
  title: string;
  detail: string;
  createdAt: string;
  read: boolean;
  kind: "system" | "message" | "lease";
}

export interface DiagnosticItem {
  label: string;
  status: "ok" | "warning" | "unavailable" | "denied";
  detail: string;
}

export interface PilotGuild { id: string; name: string; icon?: string; }
export interface PilotDirectMessage { id: string; name: string; avatarUrl?: string; type: "dm" | "group"; }
export interface PilotChannel { id: string; name: string; type: string; guildId: string; categoryName?: string; position?: number; }

export interface PilotSnapshot {
  mode: "live" | "preview";
  connection: ConnectionState;
  conversationId: string;
  conversationName?: string;
  defaultChannelId?: string;
  guilds?: PilotGuild[];
  channels?: PilotChannel[];
  directMessages?: PilotDirectMessage[];
  messages: PilotMessage[];
  typingUsers: string[];
  people: PilotPerson[];
  features: Record<FeatureKey, boolean>;
  notificationsEnabled: boolean;
  notifications: PilotNotification[];
  lease: { state: LeaseState; owner: string | null; expiresAt: string | null };
  diagnostics: DiagnosticItem[];
}

export interface PilotUpdate {
  connection?: ConnectionState;
  conversationId?: string;
  messages?: PilotMessage[];
  typingUsers?: string[];
  notifications?: PilotNotification[];
  lease?: PilotSnapshot["lease"];
  features?: Record<FeatureKey, boolean>;
}

/**
 * Transport-neutral UI operations. Implementations must map these operations only to
 * verified handlers in the existing Pilot backend. Live update subscription must
 * retain the existing history/latest-message polling and reconnect behavior.
 * This interface intentionally contains no guessed HTTP paths, payload formats,
 * tokens, or permission rules.
 */
export interface PilotApi {
  getSnapshot(signal?: AbortSignal): Promise<PilotSnapshot>;
  subscribeToUpdates(conversationId: string, onUpdate: (update: PilotUpdate) => void, signal?: AbortSignal): () => void;
  listPeople(query: string, signal?: AbortSignal): Promise<PilotPerson[]>;
  openDirectMessage(personId: string): Promise<{ conversationId: string; messages: PilotMessage[] }>;
  openExistingDirectMessage(channelId: string, name: string): Promise<{ conversationId: string; conversationName: string; messages: PilotMessage[] }>;
  selectChannel(channel: PilotChannel): Promise<{ conversationId: string; conversationName: string; messages: PilotMessage[] }>;
  sendMessage(conversationId: string, content: string, attachment?: Attachment): Promise<PilotMessage>;
  editYukiMessage(messageId: string, content: string): Promise<PilotMessage>;
  deleteYukiMessage(messageId: string): Promise<void>;
  addReaction(messageId: string, emoji: string): Promise<Reaction[]>;
  setFeatureEnabled(feature: FeatureKey, enabled: boolean): Promise<void>;
  setNotificationsEnabled(enabled: boolean): Promise<void>;
  markNotificationRead(notificationId: string): Promise<void>;
  requestTakeover(): Promise<{ state: LeaseState; owner: string | null; expiresAt: string | null }>;
  releaseTakeover(): Promise<{ state: LeaseState; owner: string | null; expiresAt: string | null }>;
  getDiagnostics(signal?: AbortSignal): Promise<DiagnosticItem[]>;
}
