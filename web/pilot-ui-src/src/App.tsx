import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import {
  Activity, ArrowLeft, Bell, BellOff, Bot, Check, CheckCheck, ChevronDown, ChevronLeft,
  ChevronRight, CircleHelp, Clock3, Command, Crown, FileText, Hash, Headphones, Image,
  Info, LockKeyhole, LogOut, Menu, MessageCircle, MoreHorizontal, PanelRight, Paperclip,
  Plus, Search, Send, Settings, ShieldCheck, Smile, Sparkles, Sticker, Terminal,
  ThumbsUp, Users, X, Zap,
} from "lucide-react";
import type { Attachment, ConnectionState, FeatureKey, LeaseState, PilotApi, PilotMessage, PilotPerson, PilotSnapshot, PilotChannel, PilotGuild } from "./api/pilotContract";
import { logoutPilot } from "./api/liveAdapter";

type Page = "chat" | "people" | "control" | "notifications" | "diagnostics";
type ControlSection = "flight" | "ownership" | "features" | "notifications" | "diagnostics";

function YukiMark({ size = 22 }: { size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 32 32" fill="none">
      <path d="M16 3.5 18.5 11l7.2-3.4-3.4 7.2 7.2 2.5-7.2 2.5 3.4 7.2-7.2-3.4L16 31l-2.5-7.4-7.2 3.4 3.4-7.2-7.2-2.5 7.2-2.5-3.4-7.2 7.2 3.4L16 3.5Z" fill="currentColor" opacity=".9" />
      <circle cx="16" cy="17.2" r="5.1" fill="#232428" />
      <circle cx="14.1" cy="16.7" r=".85" fill="white" />
      <circle cx="17.9" cy="16.7" r=".85" fill="white" />
      <path d="M14.4 19.2c.9.8 2.3.8 3.2 0" stroke="white" strokeWidth=".9" strokeLinecap="round" />
    </svg>
  );
}

function Avatar({ name, kind, size = "normal", src, onClick }: { name: string; kind?: PilotMessage["authorKind"] | "person"; size?: "small" | "normal" | "large"; src?: string; onClick?: () => void }) {
  const [imageFailed, setImageFailed] = useState(false);
  const initials = name.split(" ").map((part) => part[0]).slice(0, 2).join("").toUpperCase();
  const content = kind === "yuki" ? <YukiMark size={size === "large" ? 27 : size === "small" ? 16 : 20} /> : src && !imageFailed ? <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setImageFailed(true)} /> : initials;
  return (
    <button type="button" className={`avatar avatar-${kind ?? "person"} avatar-${size}${src && !imageFailed ? " avatar-has-image" : ""}${onClick ? " avatar-clickable" : ""}`} onClick={onClick} aria-label={`Open ${name} profile`} title={`Open ${name} profile`}>
      {content}
    </button>
  );
}

function IconButton({ label, onClick, children, className = "", disabled = false }: { label: string; onClick?: () => void; children: ReactNode; className?: string; disabled?: boolean }) {
  return <button type="button" className={`icon-button ${className}`} aria-label={label} title={label} onClick={onClick} disabled={disabled}>{children}</button>;
}

function StatusPill({ state, mode }: { state: ConnectionState; mode: PilotSnapshot["mode"] }) {
  const label = mode === "preview" ? "PREVIEW · SAMPLE DATA" : state === "connected" ? "CONNECTED" : state === "connecting" ? "CONNECTING" : state === "reconnecting" ? "RECONNECTING" : state === "permission-denied" ? "ACCESS DENIED" : "UNAVAILABLE";
  return <span className={`status-pill ${mode === "preview" ? "status-preview" : `status-${state}`}`}><span className="status-dot" />{label}</span>;
}

function PresenceDot({ presence }: { presence: PilotPerson["presence"] }) {
  return <span className={`presence-dot presence-${presence}`} aria-label={`Presence: ${presence}`} title={`Presence: ${presence}`} />;
}

function WorkspaceRail({ view, onNavigate, onHome, onHelp }: { view: Page; onNavigate: (page: Page) => void; onHome: () => void; onHelp: () => void }) {
  return (
    <nav className="workspace-rail" aria-label="Workspace navigation">
      <button className="rail-brand" onClick={onHome} title="Yuki Pilot workspace" aria-label="Yuki Pilot workspace"><YukiMark size={27} /></button>
      <div className="rail-divider" />
      <button className={`rail-item${view === "chat" ? " rail-active" : ""}`} onClick={onHome} title="Pilot chat" aria-label="Pilot chat"><MessageCircle size={21} /><span className="rail-indicator" /></button>
      <button className={`rail-item${view === "people" ? " rail-active" : ""}`} onClick={() => onNavigate("people")} title="People" aria-label="People"><Users size={21} /><span className="rail-indicator" /></button>
      <button className={`rail-item${view === "notifications" ? " rail-active" : ""}`} onClick={() => onNavigate("notifications")} title="Notifications" aria-label="Notifications"><Bell size={20} /><span className="rail-unread" /></button>
      <div className="rail-divider rail-divider-lower" />
      <button className={`rail-item${view === "control" || view === "diagnostics" ? " rail-active" : ""}`} onClick={() => onNavigate("control")} title="Control Center" aria-label="Control Center"><Settings size={21} /><span className="rail-indicator" /></button>
      <div className="rail-spacer" />
      <button className="rail-item rail-help" onClick={onHelp} title="Help and integration notes" aria-label="Help and integration notes"><CircleHelp size={20} /></button>
      <div className="rail-profile"><Avatar name="Pilot operator" size="small" kind="person" /></div>
    </nav>
  );
}

function Sidebar({ view, selectedDm, people, channels, selectedChannelId, defaultChannel, guilds, onNavigate, onChannel, onOpenDm, onCloseMobile, onOpenSearch, onToast, onLogout }: {
  people: PilotPerson[]; channels: PilotChannel[]; guilds: PilotGuild[]; selectedChannelId: string; defaultChannel?: PilotChannel;
  view: Page; selectedDm: string | null; onNavigate: (page: Page) => void; onChannel: (channel: PilotChannel) => void;
  onOpenDm: (person: PilotPerson) => void; onCloseMobile?: () => void; onOpenSearch: () => void; onToast: (message: string) => void; onLogout: () => void;
}) {
  const [channelsOpen, setChannelsOpen] = useState(true);
  const [dmsOpen, setDmsOpen] = useState(true);
  const channelClick = (channel: PilotChannel) => { onChannel(channel); onNavigate("chat"); onCloseMobile?.(); };
  const dmClick = (person: PilotPerson) => { onOpenDm(person); onCloseMobile?.(); };
  const groupedChannels = (guildId: string) => {
    const groups = new Map<string, PilotChannel[]>();
    channels.filter((channel) => channel.guildId === guildId).forEach((channel) => {
      const category = channel.categoryName || "Text Channels";
      const items = groups.get(category) ?? [];
      items.push(channel);
      groups.set(category, items);
    });
    return [...groups.entries()];
  };
  const section = (title: string, open: boolean, toggle: () => void) => (
    <button className="section-label" type="button" aria-expanded={open} onClick={toggle}><span>{title}</span><ChevronDown className={open ? "" : "chevron-collapsed"} size={13} /></button>
  );

  return (
    <aside className="channel-sidebar" aria-label="Channels and direct messages">
      <div className="sidebar-workspace">
        <div className="workspace-heading"><span className="workspace-mark"><YukiMark size={18} /></span><div className="workspace-copy"><strong>YAI · PILOT</strong><span>Yuki control workspace</span></div><ChevronDown size={15} /></div>
        {onCloseMobile && <IconButton label="Close navigation" onClick={onCloseMobile}><X size={19} /></IconButton>}
      </div>
      <div className="sidebar-scroll">
        <button className={`sidebar-nav-row${view === "chat" && !selectedDm ? " sidebar-nav-selected" : ""}`} onClick={() => defaultChannel && channelClick(defaultChannel)} disabled={!defaultChannel}><MessageCircle size={18} /><span>Yuki Pilot</span><span className="nav-unread-dot" /></button>
        <button className={`sidebar-nav-row${view === "people" ? " sidebar-nav-selected" : ""}`} onClick={() => { onNavigate("people"); onCloseMobile?.(); }}><Users size={18} /><span>People</span></button>
        <button className={`sidebar-nav-row${view === "notifications" ? " sidebar-nav-selected" : ""}`} onClick={() => { onNavigate("notifications"); onCloseMobile?.(); }}><Bell size={18} /><span>Notifications</span></button>
        <button className="sidebar-nav-row sidebar-search" onClick={onOpenSearch}><Search size={18} /><span>Search channels &amp; people</span><span className="shortcut-hint">⌘ K</span></button>
        <div className="sidebar-section">{section("SERVERS & CHANNELS", channelsOpen, () => setChannelsOpen((value) => !value))}
          {channelsOpen && <div className="section-content">
            {channels.length === 0 && <div className="sidebar-empty">No accessible text channels</div>}
            {guilds.map((guild) => <div className="guild-channel-group" key={guild.id}><div className="guild-channel-heading"><span className="guild-icon-wrap"><span className="guild-icon-fallback">{guild.name.slice(0, 2).toUpperCase()}</span>{guild.icon && <img src={guild.icon} alt="" loading="lazy" referrerPolicy="no-referrer" onError={(event) => { event.currentTarget.style.display = "none"; }} />}</span><span>{guild.name}</span></div>{groupedChannels(guild.id).map(([category, items]) => <div className="guild-category-group" key={`${guild.id}-${category}`}><div className="guild-category-heading">{category}</div>{items.map((channel) => <button key={channel.id} className={`channel-row${view === "chat" && selectedChannelId === channel.id && !selectedDm ? " channel-selected" : ""}`} onClick={() => channelClick(channel)}><Hash size={17} /><span>{channel.name}</span></button>)}</div>)}</div>)}
          </div>}
        </div>
        <div className="sidebar-section">{section("MEMBERS", dmsOpen, () => setDmsOpen((value) => !value))}
          {dmsOpen && <div className="section-content dm-section">
            {people.slice(0, 15).map((person) => <button key={person.id} className={`dm-row${selectedDm === person.id && view === "chat" ? " dm-selected" : ""}`} onClick={() => dmClick(person)}><span className="dm-avatar-wrap"><Avatar name={person.displayName} src={person.avatarUrl} size="small" /><PresenceDot presence={person.presence} /></span><span className="dm-name">{person.displayName}</span></button>)}
            <button className="add-dm-row" onClick={() => { onNavigate("people"); onCloseMobile?.(); }}><Plus size={16} /><span>Find or start a conversation</span></button>
          </div>}
        </div>
      </div>
      <div className="sidebar-footer">
        <div className="user-mini"><div className="avatar avatar-person avatar-small">PO</div><div className="user-mini-copy"><strong>Pilot operator</strong><span>Live session</span></div><IconButton label="Lock Pilot session" onClick={onLogout}><LogOut size={17} /></IconButton></div>
      </div>
    </aside>
  );
}

function MessageRow({ message, grouped, onProfile, onReact, onEdit, onDelete, onReply, onCopy, onToast }: {
  message: PilotMessage; grouped: boolean; onProfile: (name: string) => void; onReact: (messageId: string, emoji: string) => void;
  onEdit: (messageId: string, content: string) => Promise<void>; onDelete: (messageId: string) => Promise<void>;
  onReply: (name: string) => void; onCopy: (content: string) => void; onToast: (message: string) => void;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [editText, setEditText] = useState(message.content);
  const [saving, setSaving] = useState(false);
  const yukiMessage = message.authorKind === "yuki" && !message.deleted;
  const saveEdit = async () => {
    if (!editText.trim()) return;
    setSaving(true);
    try { await onEdit(message.id, editText.trim()); setEditing(false); }
    catch { onToast("This action is unavailable until the verified Pilot backend is connected."); }
    finally { setSaving(false); }
  };
  const deleteMessage = async () => {
    setMenuOpen(false);
    try { await onDelete(message.id); }
    catch { onToast("This action is unavailable until the verified Pilot backend is connected."); }
  };

  return (
    <article className={`message-row${grouped ? " message-grouped" : ""}${message.deleted ? " message-deleted" : ""}`} onContextMenu={(event) => { event.preventDefault(); setMenuOpen(true); }}>
      <div className="message-avatar">{!grouped && <Avatar name={message.authorName} src={message.avatarUrl} kind={message.authorKind} onClick={() => onProfile(message.authorName)} />}</div>
      <div className="message-content">
        {!grouped && <div className="message-meta"><button className={`message-author author-${message.authorKind}`} onClick={() => onProfile(message.authorName)}>{message.authorName}</button>{message.authorKind === "yuki" && <span className="bot-tag"><Bot size={11} />BOT</span>}<time>{message.createdAt}</time>{message.edited && <span className="edited-tag">(edited)</span>}</div>}
        {grouped && <time className="group-time">{message.createdAt}</time>}
        {editing ? <div className="edit-message-form"><textarea autoFocus value={editText} onChange={(event) => setEditText(event.target.value)} aria-label="Edit Yuki message" onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void saveEdit(); } if (event.key === "Escape") setEditing(false); }} /><div className="edit-message-actions"><span>Escape to cancel · Enter to save</span><button onClick={() => setEditing(false)}>Cancel</button><button className="button-primary button-small" onClick={() => void saveEdit()} disabled={saving}>{saving ? "Saving…" : "Save"}</button></div></div> : <div className="message-text">{message.content}</div>}
        {message.attachment && !message.deleted && <div className="attachment-preview"><span className="attachment-icon"><FileText size={19} /></span><span className="attachment-info"><strong>{message.attachment.name}</strong><small>{Math.max(1, Math.round(message.attachment.size / 1024))} KB · live Pilot</small></span><span className="attachment-label">ATTACHMENT</span></div>}
        {!message.deleted && message.reactions.length > 0 && <div className="reaction-list">{message.reactions.map((reaction) => <button key={reaction.emoji} className={`reaction-chip${reaction.reacted ? " reaction-selected" : ""}`} onClick={() => onReact(message.id, reaction.emoji)} aria-label={`${reaction.emoji} reaction, ${reaction.count} people`}>{reaction.emoji}<span>{reaction.count}</span></button>)}<button className="reaction-add" onClick={() => onReact(message.id, "👍")} aria-label="Add a thumbs up reaction"><Smile size={15} /><Plus size={11} /></button></div>}
        {!message.deleted && message.authorKind !== "system" && <div className="message-toolbar" aria-label="Message actions">
          <button title="Add reaction" aria-label="Add reaction" onClick={() => onReact(message.id, "👍")}><Smile size={16} /></button>
          <button title="Reply" aria-label="Reply" onClick={() => onReply(message.authorName)}><MessageCircle size={15} /></button>
          <button title="More actions" aria-label="More message actions" onClick={() => setMenuOpen((value) => !value)}><MoreHorizontal size={17} /></button>
        </div>}
        {menuOpen && <>
          <button className="menu-dismiss" aria-label="Close message menu" onClick={() => setMenuOpen(false)} />
          <div className="message-context-menu" role="menu">
            <button role="menuitem" onClick={() => { onReact(message.id, "✨"); setMenuOpen(false); }}><Sparkles size={15} /> Add a reaction</button>
            <button role="menuitem" onClick={() => { onReply(message.authorName); setMenuOpen(false); }}><MessageCircle size={15} /> Reply</button>
            <button role="menuitem" onClick={() => { onCopy(message.content); setMenuOpen(false); }}><FileText size={15} /> Copy text</button>
            {yukiMessage && <><div className="menu-separator" /><button role="menuitem" onClick={() => { setEditText(message.content); setEditing(true); setMenuOpen(false); }}><FileText size={15} /> Edit Yuki message</button><button role="menuitem" className="menu-danger" onClick={() => void deleteMessage()}><X size={15} /> Delete Yuki message</button></>}
          </div>
        </>}
      </div>
    </article>
  );
}

function Composer({ onSend, onToast, replyTo, clearReply, typingUsers, placeholder, disabled = false }: { onSend: (content: string, attachment?: Attachment) => Promise<void>; onToast: (message: string) => void; replyTo: string | null; clearReply: () => void; typingUsers: string[]; placeholder: string; disabled?: boolean }) {
  const [draft, setDraft] = useState("");
  const [attachment, setAttachment] = useState<Attachment | undefined>();
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const canSend = Boolean((draft.trim() || attachment) && !disabled);
  const submit = async () => {
    if (!canSend || busy) return;
    setBusy(true);
    try { await onSend(draft.trim(), attachment); setDraft(""); setAttachment(undefined); clearReply(); }
    catch { onToast("Message was not sent. Check the existing Pilot connection and permissions."); }
    finally { setBusy(false); }
  };
  return (
    <div className="composer-area">
      {typingUsers.length > 0 && <div className="typing-indicator" aria-live="polite"><span className="typing-dots"><i /><i /><i /></span><strong>{typingUsers.slice(0, 2).join(", ")}</strong>{typingUsers.length === 1 ? " is typing…" : " are typing…"}<span className="typing-preview">live state</span></div>}
      {replyTo && <div className="reply-bar"><MessageCircle size={14} /><span>Replying to <strong>{replyTo}</strong></span><IconButton label="Cancel reply" onClick={clearReply}><X size={15} /></IconButton></div>}
      {attachment && <div className="composer-attachment"><FileText size={16} /><span>{attachment.name}</span><small>local only</small><button onClick={() => setAttachment(undefined)} aria-label="Remove attachment"><X size={15} /></button></div>}
      <div className="composer-box">
        <IconButton label="Attach a file (live Pilot)" onClick={() => fileRef.current?.click()}><Plus size={21} /></IconButton>
        <input ref={fileRef} type="file" className="visually-hidden" disabled />
        <textarea className="composer-input" value={draft} placeholder={replyTo ? `Reply to ${replyTo}` : placeholder} aria-label="Write a message" rows={1} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void submit(); } }} />
        <div className="composer-tools"><button className="composer-tool" title="GIF picker unavailable until a verified Pilot GIF provider is connected" aria-label="GIF picker unavailable" disabled><Sticker size={18} /></button><button className="composer-tool" title="Emoji reactions are available on messages" aria-label="Emoji information" onClick={() => onToast("Use the reaction buttons on a message to add an emoji in Pilot.")}><Smile size={18} /></button><button className={`send-button${canSend ? " send-active" : ""}`} aria-label="Send message locally" title="Send message (Pilot)" disabled={!canSend || busy} onClick={() => void submit()}>{busy ? <span className="send-spinner" /> : <Send size={17} />}</button></div>
      </div>
      <div className="composer-footnote"><span><strong>Live Pilot.</strong> Messages are sent through the authenticated Pilot session.</span><span className="composer-enter">Enter to send · Shift+Enter for new line</span></div>
    </div>
  );
}

function Conversation({ snapshot, conversationName, isDm, api, onToast, onProfile }: { snapshot: PilotSnapshot; conversationName: string; isDm: boolean; api: PilotApi; onToast: (message: string) => void; onProfile: (name: string) => void }) {
  const [messages, setMessages] = useState(snapshot.mode === "preview" && isDm ? [] : snapshot.messages);
  const [replyTo, setReplyTo] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => { setMessages(snapshot.mode === "preview" && isDm ? [] : snapshot.messages); }, [snapshot.messages, snapshot.mode, isDm]);
  useEffect(() => { if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight; }, [messages.length]);

  const send = async (content: string, attachment?: Attachment) => {
    const text = replyTo ? `@${replyTo} ${content}` : content;
    const result = await api.sendMessage(snapshot.conversationId, text, attachment);
    setMessages((current) => [...current, result]);
    onToast("Message sent through the Pilot API.");
  };
  const edit = async (id: string, content: string) => {
    const result = await api.editYukiMessage(id, content);
    setMessages((current) => current.map((message) => message.id === id ? result : message));
    onToast("Yuki's message was updated.");
  };
  const remove = async (id: string) => {
    if (!window.confirm("Delete this Yuki message from Discord? This cannot be undone.")) return;
    await api.deleteYukiMessage(id);
    setMessages((current) => current.map((entry) => entry.id === id ? { ...entry, deleted: true, content: "This message was deleted in the Pilot.", reactions: [], attachment: undefined } : entry));
    onToast("Yuki's message was deleted.");
  };
  const react = async (messageId: string, emoji: string) => {
    const reactions = await api.addReaction(messageId, emoji);
    setMessages((current) => current.map((message) => message.id === messageId ? { ...message, reactions } : message));
  };
  const copy = async (text: string) => { try { await navigator.clipboard.writeText(text); onToast("Message text copied."); } catch { onToast("Clipboard access is unavailable in this browser."); } };

  return (
    <div className="conversation-layout">
      <div className="conversation-scroll" ref={listRef} role="log" aria-label={`${conversationName} conversation`} aria-live="polite">
        <div className="channel-welcome">
          <div className="welcome-glyph"><Hash size={31} /></div>
          <h1>{isDm ? conversationName : `Welcome to #${conversationName}`}</h1>
          <p>{isDm ? "A direct conversation with this Discord member." : "This is the beginning of the conversation."}</p>
          <span className="welcome-note"><Info size={13} />{snapshot.mode === "preview" ? isDm ? "DIRECT MESSAGE" : "LIVE PILOT CONVERSATION" : "PILOT CONVERSATION"}</span>
        </div>
        {messages.length > 0 && <div className="messages-date-divider"><span />TODAY<span /></div>}
        <div className="message-list">{messages.map((message, index) => <MessageRow key={message.id} message={message} grouped={index > 0 && messages[index - 1].authorId === message.authorId && !message.deleted} onProfile={onProfile} onReact={(id, emoji) => void react(id, emoji).catch(() => onToast("Discord refused to add that reaction."))} onEdit={edit} onDelete={remove} onReply={(name) => setReplyTo(name)} onCopy={(text) => void copy(text)} onToast={onToast} />)}</div>
        {messages.length === 0 && <div className="empty-state dm-no-history"><MessageCircle size={22} /><strong>{snapshot.mode === "preview" ? isDm ? "No messages in this DM" : "No messages in this conversation" : snapshot.connection === "permission-denied" ? "Message history access denied" : snapshot.connection === "connected" ? "No messages yet" : "Message history unavailable"}</strong><span>{snapshot.mode === "preview" ? "Live history isn't connected; messages you send appear only in this preview." : snapshot.connection === "connected" ? "Start a conversation when you're ready." : "Reconnect or check permissions to load message history."}</span></div>}
        <div className="reconnect-inline"><span className="reconnect-dot" />{snapshot.mode === "preview" ? "Live history and newest-message polling are not connected." : snapshot.connection === "connected" ? "Connected to the Pilot update stream." : snapshot.connection === "reconnecting" ? "Reconnecting to the Pilot update stream…" : snapshot.connection === "permission-denied" ? "You don't have permission to view this conversation." : "Live updates are unavailable."}</div>
      </div>
      <Composer onSend={send} onToast={onToast} replyTo={replyTo} clearReply={() => setReplyTo(null)} typingUsers={snapshot.typingUsers} disabled={snapshot.lease.state !== "held-by-you"} placeholder={`Message ${isDm ? conversationName : `#${conversationName}`}`} />
    </div>
  );
}

function Header({ view, snapshot, conversationName, conversationAvatar, isDm, onToggleDetails, detailsOpen, onOpenSearch, onOpenNotifications, onBack, onToast }: { view: Page; snapshot: PilotSnapshot; conversationName: string; conversationAvatar?: string; isDm: boolean; onToggleDetails: () => void; detailsOpen: boolean; onOpenSearch: () => void; onOpenNotifications: () => void; onBack: () => void; onToast: (message: string) => void }) {
  const title = view === "chat" ? conversationName : view === "people" ? "People" : view === "control" ? "Control Center" : view === "notifications" ? "Notifications" : "Diagnostics";
  const desc = view === "chat" ? isDm ? "Direct message · incoming activity" : "Yuki's Pilot conversation" : view === "people" ? "Member directory" : view === "control" ? "Flight Systems · owner tools" : view === "notifications" ? "Pilot activity" : "Connection status";
  return (
    <header className="main-header">
      <IconButton className="mobile-menu-button" label="Open navigation" onClick={onBack}><Menu size={20} /></IconButton>
      <div className="header-title-icon">{view === "chat" ? isDm ? <Avatar name={conversationName} src={conversationAvatar} size="small" /> : <Hash size={20} /> : view === "people" ? <Users size={19} /> : view === "notifications" ? <Bell size={19} /> : view === "diagnostics" ? <Activity size={19} /> : <Settings size={19} />}</div>
      <div className="header-title"><div><strong>{title}</strong>{view === "chat" && !isDm && <span className="header-title-badge">YUKI BOT</span>}</div><span>{desc}</span></div>
      <div className="header-controls">
        <StatusPill state={snapshot.connection} mode={snapshot.mode} />
        <span className="header-divider" />
        <button className="header-action" onClick={onOpenNotifications} title="Notifications" aria-label="Open notifications"><Bell size={18} /><span className="header-unread" /></button>
        <button className="header-action header-search-trigger" onClick={onOpenSearch} title="Search channels and people" aria-label="Search"><Search size={18} /></button>
        {view === "chat" && <button className={`header-action header-members${detailsOpen ? " header-action-active" : ""}`} onClick={onToggleDetails} title="Toggle member details" aria-label="Toggle member details"><Users size={18} /></button>}
        <button className="header-action header-help" onClick={() => onToast("Integration guidance is in INTEGRATION.md. The private repository is not connected in this session.")} title="Pilot integration help" aria-label="Pilot integration help"><CircleHelp size={18} /></button>
      </div>
    </header>
  );
}

function MemberPanel({ people, onProfile, onClose }: { people: PilotPerson[]; onProfile: (name: string) => void; onClose: () => void }) {
  return (
    <aside className="member-panel" aria-label="People and channel details">
      <div className="panel-heading"><span>DETAILS</span><IconButton label="Close member details" onClick={onClose}><X size={17} /></IconButton></div>
      <div className="server-card"><div className="server-card-glyph"><YukiMark size={24} /></div><div><strong>Yuki Pilot</strong><span>Bot control workspace</span></div><span className="preview-chip-small">LIVE</span></div>
      <div className="panel-divider" />
      <div className="panel-section-heading"><span>MEMBERS</span><span>{people.length + 1}</span></div>
      <button className="member-row" onClick={() => onProfile("Yuki")}><span className="member-avatar-wrap"><Avatar name="Yuki" kind="yuki" size="small" /><PresenceDot presence="unknown" /></span><span><strong>Yuki</strong><small>Bot · not connected</small></span><span className="member-role-pill">BOT</span></button>
      {people.map((person) => <button className="member-row" key={person.id} onClick={() => onProfile(person.displayName)}><span className="member-avatar-wrap"><Avatar name={person.displayName} src={person.avatarUrl} size="small" /><PresenceDot presence={person.presence} /></span><span><strong>{person.displayName}</strong><small>{person.role}</small></span></button>)}
      <div className="panel-divider" />
      <div className="panel-section-heading"><span>CHANNEL INFO</span></div>
      <div className="channel-about"><Hash size={15} /><span># yuki-pilot</span></div>
      <p className="panel-about-copy">Pilot chat and bot operations. Live channel topic is unavailable until connected.</p>
      <button className="panel-link" onClick={() => onProfile("Yuki")}><Bot size={15} /> View Yuki profile <ChevronRight size={14} /></button>
      <div className="panel-note"><LockKeyhole size={14} /><span>Permissions and ownership are enforced by the Pilot backend.</span></div>
    </aside>
  );
}

function PeopleView({ people, query, setQuery, onProfile, onOpenDm, onToast }: { people: PilotPerson[]; query: string; setQuery: (value: string) => void; onProfile: (name: string) => void; onOpenDm: (person: PilotPerson) => void; onToast: (message: string) => void }) {
  const filtered = people.filter((person) => `${person.displayName} ${person.handle} ${person.role}`.toLowerCase().includes(query.toLowerCase()));
  return <section className="directory-view">
    <div className="directory-header"><div><span className="eyebrow">YAI · PILOT WORKSPACE</span><h1>People</h1><p>Browse the member directory and start a direct message.</p></div><span className="directory-state"><span className="state-hollow-dot" />Sample directory</span></div>
    <div className="directory-toolbar"><div className="directory-search"><Search size={17} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search people" aria-label="Search people" /><kbd>/</kbd></div><span className="directory-count">{filtered.length} sample {filtered.length === 1 ? "member" : "members"}</span></div>
    <div className="directory-list-heading"><span>MEMBERS</span><span>STATUS</span></div>
    {filtered.length ? <div className="directory-list">{filtered.map((person) => <article className="directory-person" key={person.id}>
      <Avatar name={person.displayName} src={person.avatarUrl} size="normal" onClick={() => onProfile(person.displayName)} />
      <button className="directory-person-main" onClick={() => onProfile(person.displayName)}><strong>{person.displayName}</strong><span>@{person.handle} <i>·</i> {person.role}</span></button>
      <span className="directory-presence"><PresenceDot presence={person.presence} />{person.presence}</span>
      <button className="button-secondary" onClick={() => { onOpenDm(person); onToast("Opened a DM. Live conversations require the existing Pilot backend."); }}><MessageCircle size={15} /> Message</button>
    </article>)}</div> : <div className="empty-state"><Search size={24} /><strong>No members match</strong><span>Try another name or handle.</span></div>}
    <div className="directory-footnote"><Info size={15} />Member results come from servers shared with Yuki. DM access is verified by the existing Pilot backend.</div>
  </section>;
}

function ToggleRow({ title, description, checked, onChange, disabled = false }: { title: string; description: string; checked: boolean; onChange: (value: boolean) => void; disabled?: boolean }) {
  return <div className={`toggle-row${disabled ? " toggle-disabled" : ""}`}><div className="toggle-copy"><strong>{title}</strong><span>{description}</span></div><button type="button" className={`switch${checked ? " switch-on" : ""}`} role="switch" aria-checked={checked} aria-label={title} onClick={() => !disabled && onChange(!checked)} disabled={disabled}><span /></button></div>;
}

function ControlCenter({ snapshot, section, setSection, onFeature, onNotifications, onTakeover, onRelease, onDiagnostics, onToast }: {
  snapshot: PilotSnapshot; section: ControlSection; setSection: (section: ControlSection) => void;
  onFeature: (key: FeatureKey, value: boolean) => void; onNotifications: (value: boolean) => void;
  onTakeover: () => void; onRelease: () => void; onDiagnostics: () => void; onToast: (message: string) => void;
}) {
  const [diagnosticsBusy, setDiagnosticsBusy] = useState(false);
  const sidebarItems: { id: ControlSection; title: string; icon: ReactNode }[] = [
    { id: "flight", title: "Flight Systems", icon: <Activity size={17} /> },
    { id: "ownership", title: "Takeover & owner", icon: <Crown size={17} /> },
    { id: "features", title: "Feature toggles", icon: <Zap size={17} /> },
    { id: "notifications", title: "Notifications", icon: <Bell size={17} /> },
    { id: "diagnostics", title: "Diagnostics", icon: <Terminal size={17} /> },
  ];
  const names: Record<ControlSection, string> = { flight: "Flight Systems", ownership: "Takeover & owner controls", features: "Feature toggles", notifications: "Notifications", diagnostics: "Diagnostics" };
  const requestDiagnostics = async () => { setDiagnosticsBusy(true); try { await onDiagnostics(); } finally { setDiagnosticsBusy(false); } };
  return <div className="control-center">
    <nav className="control-nav" aria-label="Control Center sections"><span className="control-nav-heading">PILOT SETTINGS</span>{sidebarItems.map((item) => <button key={item.id} className={`control-nav-row${section === item.id ? " control-nav-selected" : ""}`} onClick={() => setSection(item.id)}>{item.icon}<span>{item.title}</span>{section === item.id && <ChevronRight size={14} />}</button>)}<div className="control-nav-note"><ShieldCheck size={15} /><span>Owner access is verified by the connected Pilot backend.</span></div></nav>
    <section className="control-content"><div className="control-breadcrumb"><span>Yuki Pilot</span><ChevronRight size={14} /><strong>{names[section]}</strong></div>
      <div className="control-page-heading"><div><span className="eyebrow">CONTROL CENTER</span><h1>{names[section]}</h1><p>{section === "flight" ? "Inspect Pilot system availability and operational status." : section === "ownership" ? "Manage operator takeover and owner access." : section === "features" ? "Configure Yuki's independent response features." : section === "notifications" ? "Review incoming activity captured while Pilot mode is active." : "Inspect connection and permission diagnostics."}</p></div><StatusPill state={snapshot.connection} mode={snapshot.mode} /></div>
      {section === "flight" && <>
        <div className="flight-state-banner"><span className="flight-state-icon"><Activity size={20} /></span><div><strong>{snapshot.connection === "connected" ? "Yuki is connected" : snapshot.connection === "reconnecting" ? "Reconnecting to Yuki" : "Yuki is unavailable"}</strong><span>Live state from the authenticated Pilot backend.</span></div><span className="status-pending">{snapshot.connection.toUpperCase()}</span></div>
        <div className="settings-section"><h2>System status</h2><p className="section-caption">Live diagnostics returned by the existing Pilot API.</p><div className="status-list">{snapshot.diagnostics.map((item) => <div className="status-row" key={item.label}><span className="status-row-icon"><Activity size={17} /></span><span className="status-row-copy"><strong>{item.label}</strong><small>{item.detail}</small></span><span className={item.status === "ok" ? "status-row-available" : "status-row-unavailable"}>{item.status}</span></div>)}</div></div>
        <div className="settings-section compact-section"><h2>Quick access</h2><div className="quick-access-row"><button className="quick-access-button" onClick={() => setSection("features")}><Zap size={17} /><span>Feature toggles</span><ChevronRight size={15} /></button><button className="quick-access-button" onClick={() => setSection("ownership")}><Crown size={17} /><span>Takeover &amp; owner</span><ChevronRight size={15} /></button><button className="quick-access-button" onClick={() => setSection("diagnostics")}><Terminal size={17} /><span>Diagnostics</span><ChevronRight size={15} /></button></div></div>
      </>}
      {section === "ownership" && <div className="settings-section ownership-section"><h2>Operator lease</h2><p className="section-caption">Takeover and lease status are authoritative only when confirmed by the existing owner-protected backend.</p><div className="lease-panel"><div className="lease-panel-top"><div className="lease-icon"><Crown size={21} /></div><div><strong>{snapshot.lease.state === "held-by-you" ? "Lease held by you" : snapshot.lease.state === "held-by-another" ? "Lease held by another operator" : snapshot.lease.state === "permission-denied" ? "Owner permission not verified" : "Lease status unavailable"}</strong><span>{snapshot.lease.owner ? `Current owner: ${snapshot.lease.owner}` : "Connect to verify ownership and availability."}</span></div><span className="lease-status">{snapshot.lease.state === "held-by-you" ? "ACTIVE" : "UNKNOWN"}</span></div>{snapshot.lease.expiresAt && <div className="lease-time"><Clock3 size={14} /> Expires {snapshot.lease.expiresAt}</div>}<div className="lease-actions"><button className="button-primary" onClick={onTakeover} disabled={snapshot.lease.state === "held-by-you" || snapshot.lease.state === "held-by-another"}><LockKeyhole size={15} />Request takeover</button><button className="button-secondary" onClick={onRelease} disabled={snapshot.lease.state !== "held-by-you"}><LogOut size={15} />Release lease</button></div><div className="lease-preview-warning"><Info size={14} />The backend enforces the active operator lease before allowing control actions.</div></div>
        <div className="settings-section inner-settings"><h2>Owner controls</h2><div className="owner-guard"><ShieldCheck size={18} /><div><strong>Permission check required</strong><span>Owner-only controls will unlock only after the existing Pilot permission checks confirm access.</span></div><span className="role-pill">NOT VERIFIED</span></div></div></div>}
      {section === "features" && <div className="settings-section"><h2>Yuki response features</h2><p className="section-caption">These controls remain independent. Changes are applied through the authenticated Pilot session.</p><div className="feature-list"><ToggleRow title="Thinking GIFs" description="Allow GIF responses while Yuki is thinking. Requires the existing feature permission." checked={snapshot.features.thinkingGif} onChange={(value) => onFeature("thinkingGif", value)} /><ToggleRow title="Searching the Web GIFs" description="Allow GIF responses while Yuki searches the web. This toggle is independent from Thinking GIFs." checked={snapshot.features.searchingGif} onChange={(value) => onFeature("searchingGif", value)} /></div><div className="feature-preview-note"><Sparkles size={15} /><span>Live session toggles · backend settings were not changed</span></div></div>}
      {section === "notifications" && <div className="settings-section"><h2>Notification activity</h2><p className="section-caption">The existing API exposes incoming activity, but not notification preferences.</p><div className="feature-list"><ToggleRow title="Incoming Pilot activity" description="Activity is displayed from the server feed; delivery preferences are not configurable here." checked={snapshot.notificationsEnabled} onChange={onNotifications} disabled /><div className="toggle-row"><div className="toggle-copy"><strong>Message previews</strong><span>Show a short message excerpt in notifications.</span></div><button className="switch switch-disabled" role="switch" aria-checked="false" aria-label="Message previews unavailable" disabled><span /></button></div><div className="toggle-row"><div className="toggle-copy"><strong>Sound</strong><span>Notification audio is not exposed by the current Pilot API.</span></div><button className="switch switch-disabled" role="switch" aria-checked="false" aria-label="Notification sound unavailable" disabled><span /></button></div></div><div className="feature-preview-note"><Info size={15} /><span>Notification preferences are not exposed by the current API.</span></div></div>}
      {section === "diagnostics" && <div className="settings-section"><div className="diagnostics-title-row"><div><h2>Connection diagnostics</h2><p className="section-caption">Unknown or unavailable states are shown explicitly; they aren't treated as empty or healthy.</p></div><button className="button-secondary" onClick={() => void requestDiagnostics()} disabled={diagnosticsBusy}><Activity size={15} />{diagnosticsBusy ? "Checking…" : "Refresh"}</button></div><div className="diagnostic-list">{snapshot.diagnostics.map((item) => <div className="diagnostic-row" key={item.label}><span className={`diagnostic-icon diagnostic-${item.status}`}>{item.status === "ok" ? <Check size={15} /> : item.status === "denied" ? <LockKeyhole size={15} /> : <Info size={15} />}</span><div><strong>{item.label}</strong><span>{item.detail}</span></div><span className={`diagnostic-status diagnostic-status-${item.status}`}>{item.status.replace("-", " ")}</span></div>)}</div><div className="diagnostic-footer"><Info size={15} /><span>Live endpoint, authentication, rate limit, and server logs require access to the existing backend.</span></div></div>}
      <div className="settings-bottom-note"><LockKeyhole size={14} /><span>Authentication, CSRF, session ownership, and Discord permissions are enforced by the existing backend.</span><button onClick={() => onToast("Protected actions are verified by the server on every request.")}>About access</button></div>
    </section>
  </div>;
}

function NotificationView({ snapshot, onRead, onToast }: { snapshot: PilotSnapshot; onRead: (id: string) => void; onToast: (message: string) => void }) {
  return <section className="notifications-view"><div className="notifications-heading"><span className="eyebrow">PILOT ACTIVITY</span><h1>Notifications</h1><p>Incoming Discord activity captured while Pilot mode is active.</p></div><div className="notification-list">{snapshot.notifications.length ? snapshot.notifications.map((item) => <article key={item.id} className={`notification-row${item.read ? " notification-read" : ""}`}><span className={`notification-icon notification-icon-${item.kind}`}>{item.kind === "message" ? <MessageCircle size={17} /> : item.kind === "lease" ? <Crown size={17} /> : <Info size={17} />}</span><div className="notification-copy"><strong>{item.title}</strong><span>{item.detail}</span><small>{item.createdAt} · incoming activity</small></div>{!item.read && <span className="mark-read-button mark-read-unavailable" title="Read acknowledgements are not supported">Unread</span>}</article>) : <div className="empty-state"><BellOff size={25} /><strong>No incoming activity</strong><span>No incoming activity is currently available.</span></div>}</div><div className="notification-footer"><Info size={15} />Activity polling is live. The current API does not expose read acknowledgements.</div></section>;
}

function ProfileDialog({ name, people, onClose, onMessage }: { name: string; people: PilotPerson[]; onClose: () => void; onMessage: (person: PilotPerson) => void }) {
  const person = people.find((entry) => entry.displayName === name);
  const isYuki = name === "Yuki";
  const [activeTab, setActiveTab] = useState<"about" | "mutual">("about");
  useEffect(() => { const listener = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); }; document.addEventListener("keydown", listener); return () => document.removeEventListener("keydown", listener); }, [onClose]);
  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><section className="profile-dialog" role="dialog" aria-modal="true" aria-label={`${name} profile`}>
    <div className={`profile-banner${isYuki ? " profile-banner-yuki" : ""}`}><IconButton label="Close profile" onClick={onClose}><X size={18} /></IconButton><span className="profile-preview-label">DISCORD PROFILE</span></div>
    <div className="profile-avatar-large"><Avatar name={name} src={person?.avatarUrl} kind={isYuki ? "yuki" : "person"} size="large" /><PresenceDot presence={person?.presence ?? "unknown"} /></div>
    <div className="profile-main"><div className="profile-name-row"><div><h2>{name}</h2><span>{isYuki ? "Yuki bot" : `@${person?.handle ?? "preview"}`}</span></div><span className="profile-sample-tag">LIVE</span></div>
      <div className="profile-tabs"><button className={activeTab === "about" ? "profile-tab-active" : ""} onClick={() => setActiveTab("about")}>About</button><button className={activeTab === "mutual" ? "profile-tab-active" : ""} onClick={() => setActiveTab("mutual")}>Mutual spaces</button></div>
      {activeTab === "about" ? <div className="profile-about"><span className="eyebrow">ABOUT ME</span><p>{isYuki ? "Yuki's live bot profile and metadata will appear here after the existing Pilot API is connected." : person?.note ?? "Sample preview profile. Live profile details require the Pilot member directory."}</p><span className="eyebrow">ROLE</span><p>{isYuki ? "Bot identity unverified" : person?.role ?? "Unverified member"}</p></div> : <div className="profile-about mutual-empty"><Users size={20} /><span>Mutual server and channel details are not exposed by the current Pilot API.</span></div>}
      {!isYuki && person && <button className="button-primary profile-message-button" onClick={() => onMessage(person)}><MessageCircle size={16} />Message</button>}
    </div>
  </section></div>;
}

function SearchDialog({ query, setQuery, people, onClose, onProfile, onOpenDm, onNavigate }: { query: string; setQuery: (value: string) => void; people: PilotPerson[]; onClose: () => void; onProfile: (name: string) => void; onOpenDm: (person: PilotPerson) => void; onNavigate: (page: Page) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => { inputRef.current?.focus(); }, []);
  const results = people.filter((person) => `${person.displayName} ${person.handle}`.toLowerCase().includes(query.toLowerCase()));
  return <div className="modal-backdrop search-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><section className="search-dialog" role="dialog" aria-modal="true" aria-label="Search channels and people"><div className="search-dialog-input"><Search size={20} /><input ref={inputRef} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search channels, people, and messages" aria-label="Search channels, people, and messages" /><kbd>ESC</kbd><IconButton label="Close search" onClick={onClose}><X size={17} /></IconButton></div>
    <div className="search-results"><span className="search-results-heading">QUICK DESTINATIONS</span><button className="search-result-row" onClick={() => { onNavigate("chat"); onClose(); }}><span className="search-result-icon"><Hash size={17} /></span><span><strong>Pilot conversation</strong><small>Open the current Pilot channel</small></span><ChevronRight size={15} /></button><button className="search-result-row" onClick={() => { onNavigate("control"); onClose(); }}><span className="search-result-icon"><Settings size={17} /></span><span><strong>Control Center</strong><small>Flight systems and feature controls</small></span><ChevronRight size={15} /></button>
      {query && <><span className="search-results-heading search-people-heading">PEOPLE · LIVE DIRECTORY</span>{results.map((person) => <button key={person.id} className="search-result-row" onClick={() => { onProfile(person.displayName); onClose(); }}><Avatar name={person.displayName} src={person.avatarUrl} size="small" /><span><strong>{person.displayName}</strong><small>@{person.handle}</small></span><button className="search-dm-quick" aria-label={`Open DM with ${person.displayName}`} onClick={(event) => { event.stopPropagation(); onOpenDm(person); onClose(); }}><MessageCircle size={15} /></button></button>)}{!results.length && <div className="search-no-results">No people match “{query}”.</div>}</>}
      <div className="search-disclaimer"><Info size={14} />Live channel and message search is unavailable until connected.</div>
    </div><div className="search-footer"><span><kbd>↑</kbd><kbd>↓</kbd> to navigate</span><span><kbd>↵</kbd> to open</span><span><kbd>esc</kbd> to close</span></div>
  </section></div>;
}

function NotificationsPopover({ snapshot, onRead, onClose, onToast }: { snapshot: PilotSnapshot; onRead: (id: string) => void; onClose: () => void; onToast: (message: string) => void }) {
  return <><button className="popover-scrim" aria-label="Close notifications" onClick={onClose} /><section className="notification-popover" aria-label="Recent notifications"><div className="popover-heading"><strong>Notifications</strong><button onClick={() => onToast("Notification delivery preferences are not exposed by the current Pilot API.")}>Settings</button></div><span className="popover-preview-note">LIVE ACTIVITY</span>{snapshot.notifications.map((item) => <button key={item.id} className={`popover-notification${item.read ? " popover-read" : ""}`} onClick={() => { if (!item.read) onRead(item.id); }}><span className="popover-notification-icon"><Bell size={15} /></span><span><strong>{item.title}</strong><small>{item.detail}</small><em>{item.createdAt}</em></span>{!item.read && <span className="popover-unread" />}</button>)}<div className="popover-bottom"><button onClick={() => { onClose(); onToast("Open the Notifications view from the sidebar."); }}>See all activity <ChevronRight size={14} /></button></div></section></>;
}

function BottomNavigation({ view, onNavigate }: { view: Page; onNavigate: (page: Page) => void }) {
  const items: { page: Page; icon: ReactNode; label: string }[] = [
    { page: "chat", icon: <MessageCircle size={20} />, label: "Chat" },
    { page: "people", icon: <Users size={20} />, label: "People" },
    { page: "notifications", icon: <Bell size={19} />, label: "Alerts" },
    { page: "control", icon: <Settings size={19} />, label: "Control" },
  ];
  return <nav className="mobile-bottom-nav" aria-label="Main navigation">{items.map((item) => <button key={item.page} className={view === item.page || (item.page === "control" && view === "diagnostics") ? "bottom-nav-active" : ""} onClick={() => onNavigate(item.page)} aria-current={view === item.page ? "page" : undefined}>{item.icon}<span>{item.label}</span></button>)}</nav>;
}

export default function App({ api }: { api: PilotApi }) {
  const [snapshot, setSnapshot] = useState<PilotSnapshot | null>(null);
  const [view, setView] = useState<Page>("chat");
  const [controlSection, setControlSection] = useState<ControlSection>("flight");
  const [selectedDm, setSelectedDm] = useState<PilotPerson | null>(null);
  const [mobileNav, setMobileNav] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(true);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [directoryQuery, setDirectoryQuery] = useState("");
  const [directoryPeople, setDirectoryPeople] = useState<PilotPerson[] | null>(null);
  const [profileName, setProfileName] = useState<string | null>(null);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [toast, setToast] = useState("");
  const [loadingState, setLoadingState] = useState<"loading" | "ready" | "error">("loading");
  const [channel, setChannel] = useState("");
  const toastTimer = useRef<number | undefined>(undefined);
  const people = directoryPeople ?? snapshot?.people ?? [];
  const conversationName = selectedDm?.displayName ?? snapshot?.conversationName ?? "Select a channel";
  const isDm = Boolean(selectedDm);
  const notify = (message: string) => { setToast(message); window.clearTimeout(toastTimer.current); toastTimer.current = window.setTimeout(() => setToast(""), 3400); };

  useEffect(() => {
    const controller = new AbortController();
    api.getSnapshot(controller.signal).then((result) => { setSnapshot(result); setLoadingState("ready"); }).catch(() => { if (!controller.signal.aborted) setLoadingState("error"); });
    return () => controller.abort();
  }, [api]);
  useEffect(() => {
    if (!snapshot || loadingState !== "ready") return;
    const controller = new AbortController();
    api.listPeople(directoryQuery, controller.signal).then((list) => setDirectoryPeople(list)).catch(() => { if (!controller.signal.aborted) notify("People directory could not reconnect."); });
    return () => controller.abort();
  }, [api, directoryQuery, loadingState]);
  useEffect(() => {
    if (!snapshot || loadingState !== "ready") return;
    const controller = new AbortController();
    const unsubscribe = api.subscribeToUpdates(snapshot.conversationId, (update) => {
      setSnapshot((current) => current ? { ...current, ...update } : current);
    }, controller.signal);
    return () => { controller.abort(); unsubscribe(); };
  }, [api, snapshot?.conversationId, loadingState]);
  useEffect(() => {
    const handle = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); setSearchOpen(true); }
      if (event.key === "Escape") { setSearchOpen(false); setNotificationsOpen(false); setMobileNav(false); setProfileName(null); }
    };
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  }, []);

  const navigate = (page: Page) => { setView(page); setMobileNav(false); setNotificationsOpen(false); if (page === "control") setControlSection("flight"); };
  const changeChannel = async (next: PilotChannel) => {
    setSelectedDm(null); setChannel(next.id); setView("chat");
    try { const result = await api.selectChannel(next); setSnapshot((current) => current ? { ...current, conversationId: result.conversationId, conversationName: result.conversationName, messages: result.messages, typingUsers: [] } : current); }
    catch { notify("Could not load this channel. Check Yuki's channel and history permissions."); }
  };
  const openDm = async (person: PilotPerson) => {
    setSelectedDm(person); setView("chat"); setMobileNav(false);
    try { const result = await api.openDirectMessage(person.id); setSnapshot((current) => current ? { ...current, conversationId: result.conversationId, messages: result.messages, typingUsers: [] } : current); }
    catch { notify("Could not open a live DM; the existing Pilot directory is not connected."); }
  };
  const changeFeature = async (key: FeatureKey, value: boolean) => {
    if (!snapshot) return;
    try { await api.setFeatureEnabled(key, value); setSnapshot({ ...snapshot, features: { ...snapshot.features, [key]: value } }); notify(snapshot.mode === "preview" ? "Saved in live Pilot; Yuki's live setting was not changed." : "Feature setting updated."); }
    catch { notify("Feature setting was not changed. Check connection and owner permissions."); }
  };
  const changeNotifications = async (value: boolean) => {
    if (!snapshot) return;
    try { await api.setNotificationsEnabled(value); setSnapshot({ ...snapshot, notificationsEnabled: value }); notify(snapshot.mode === "preview" ? "Notification preference changed locally only." : "Notification preference updated."); }
    catch { notify("Notification preference could not be updated."); }
  };
  const markRead = async (_id: string) => {
    notify("The current Pilot API provides an activity feed but does not support read acknowledgements.");
  };
  const takeover = async () => {
    if (!snapshot) return;
    try { const lease = await api.requestTakeover(); setSnapshot({ ...snapshot, lease }); notify(lease.state === "held-by-you" ? "Takeover lease confirmed." : lease.state === "held-by-another" ? "Another operator currently holds the lease." : "Takeover is unavailable until owner access is verified."); }
    catch { notify("Takeover was not requested. Owner permission could not be verified."); }
  };
  const release = async () => {
    if (!snapshot) return;
    try { const lease = await api.releaseTakeover(); setSnapshot({ ...snapshot, lease }); notify(lease.state === "held-by-you" ? "Lease is still held." : "Lease release status is unverified."); }
    catch { notify("Lease release failed. No success was reported."); }
  };
  const refreshDiagnostics = async () => {
    if (!snapshot) return;
    try { const diagnostics = await api.getDiagnostics(); setSnapshot({ ...snapshot, diagnostics }); notify(snapshot.mode === "preview" ? "Preview diagnostics refreshed; live health is still unavailable." : "Diagnostics refreshed."); }
    catch { notify("Diagnostics could not reconnect."); }
  };
  const openProfile = (name: string) => { setProfileName(name); setNotificationsOpen(false); };
  const lockSession = async () => {
    try { await logoutPilot(); window.location.reload(); }
    catch { notify("Pilot session could not be locked. Check the connection and try again."); }
  };
  const goHome = () => { const first = snapshot?.channels?.find((item) => item.id === snapshot.defaultChannelId) ?? snapshot?.channels?.[0]; setSelectedDm(null); setView("chat"); setMobileNav(false); if (first) void changeChannel(first); };

  return <div className="app-shell">
    <WorkspaceRail view={view} onNavigate={navigate} onHome={goHome} onHelp={() => navigate("control")} />
    <div className={`desktop-sidebar${mobileNav ? " mobile-sidebar-open" : ""}`}>
      {mobileNav && <button className="mobile-sidebar-scrim" aria-label="Close navigation" onClick={() => setMobileNav(false)} />}
      <Sidebar view={view} people={people} channels={snapshot?.channels ?? []} guilds={snapshot?.guilds ?? []} selectedChannelId={channel || snapshot?.conversationId || ""} defaultChannel={snapshot?.channels?.find((item) => item.id === snapshot.defaultChannelId) ?? snapshot?.channels?.[0]} selectedDm={selectedDm?.id ?? null} onNavigate={navigate} onChannel={(next) => void changeChannel(next)} onOpenDm={(person) => void openDm(person)} onCloseMobile={mobileNav ? () => setMobileNav(false) : undefined} onOpenSearch={() => { setSearchQuery(""); setSearchOpen(true); }} onToast={notify} onLogout={() => void lockSession()} />
    </div>
    <main className={`main-column${view === "chat" ? " main-chat" : ""}`}>
      {snapshot ? <Header view={view} snapshot={snapshot} conversationName={conversationName} conversationAvatar={selectedDm?.avatarUrl} isDm={isDm} onToggleDetails={() => setDetailsOpen((value) => !value)} detailsOpen={detailsOpen} onOpenSearch={() => { setSearchQuery(""); setSearchOpen(true); }} onOpenNotifications={() => setNotificationsOpen((value) => !value)} onBack={() => setMobileNav(true)} onToast={notify} /> : <div className="main-header skeleton-header"><div className="skeleton-line" /></div>}
      <div className="main-stage">
        {loadingState === "loading" && <div className="loading-state"><span className="loading-spinner" /><strong>Opening Pilot workspace</strong><span>Checking interface state…</span></div>}
        {loadingState === "error" && <div className="error-state"><Info size={24} /><strong>Pilot could not start</strong><span>Check your session and connection, then retry.</span><button className="button-secondary" onClick={() => window.location.reload()}>Reconnect</button></div>}
        {snapshot && view === "chat" && <Conversation key={selectedDm?.id ?? channel} snapshot={snapshot} conversationName={conversationName} isDm={isDm} api={api} onToast={notify} onProfile={openProfile} />}
        {snapshot && view === "people" && <PeopleView people={people} query={directoryQuery} setQuery={setDirectoryQuery} onProfile={openProfile} onOpenDm={(person) => void openDm(person)} onToast={notify} />}
        {snapshot && view === "control" && <ControlCenter snapshot={snapshot} section={controlSection} setSection={setControlSection} onFeature={(key, value) => void changeFeature(key, value)} onNotifications={(value) => void changeNotifications(value)} onTakeover={() => void takeover()} onRelease={() => void release()} onDiagnostics={() => refreshDiagnostics()} onToast={notify} />}
        {snapshot && view === "notifications" && <NotificationView snapshot={snapshot} onRead={(id) => void markRead(id)} onToast={notify} />}
        {snapshot && view === "diagnostics" && <ControlCenter snapshot={snapshot} section="diagnostics" setSection={setControlSection} onFeature={(key, value) => void changeFeature(key, value)} onNotifications={(value) => void changeNotifications(value)} onTakeover={() => void takeover()} onRelease={() => void release()} onDiagnostics={() => refreshDiagnostics()} onToast={notify} />}
      </div>
    </main>
    {snapshot && view === "chat" && detailsOpen && <MemberPanel people={people} onProfile={openProfile} onClose={() => setDetailsOpen(false)} />}
    <BottomNavigation view={view} onNavigate={navigate} />
    {mobileNav && <div className="mobile-drawer-top"><button onClick={goHome} className="mobile-drawer-brand"><YukiMark size={21} />YAI · PILOT</button><IconButton label="Close navigation" onClick={() => setMobileNav(false)}><X size={20} /></IconButton></div>}
    {searchOpen && <SearchDialog query={searchQuery} setQuery={setSearchQuery} people={people} onClose={() => setSearchOpen(false)} onProfile={(name) => { setSearchOpen(false); openProfile(name); }} onOpenDm={(person) => { setSearchOpen(false); void openDm(person); }} onNavigate={navigate} />}
    {notificationsOpen && snapshot && <NotificationsPopover snapshot={snapshot} onRead={markRead} onClose={() => setNotificationsOpen(false)} onToast={notify} />}
    {profileName && snapshot && <ProfileDialog name={profileName} people={people} onClose={() => setProfileName(null)} onMessage={(person) => { setProfileName(null); void openDm(person); }} />}
    {toast && <div className="toast-message" role="status"><Info size={16} /><span>{toast}</span><button aria-label="Dismiss notice" onClick={() => setToast("")}><X size={14} /></button></div>}
  </div>;
}
