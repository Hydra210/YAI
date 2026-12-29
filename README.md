<div align="center">

# YUKI AI

<img src="Media/thinking.gif" width="112" alt="Yuki thinking">

### Your server's AI companion.

A personality-driven Discord bot built for conversation, context, community tools, and smarter server management.

<br>

<img src="https://img.shields.io/badge/Discord-AI%20Companion-5865F2?style=for-the-badge&logo=discord&logoColor=white" alt="Discord AI companion">
<img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">
<img src="https://img.shields.io/badge/Powered%20by-Groq-F55036?style=for-the-badge" alt="Powered by Groq">
<img src="https://img.shields.io/badge/Memory-Cloudflare%20D1-F38020?style=for-the-badge&logo=cloudflare&logoColor=white" alt="Cloudflare D1">

<br><br>

[ **Features** ](#-what-yuki-can-do) &nbsp;·&nbsp;
[ **Memory** ](#-memory--context) &nbsp;·&nbsp;
[ **Moderation** ](#-server-moderation) &nbsp;·&nbsp;
[ **Yuki Pilot** ](#-yuki-pilot) &nbsp;·&nbsp;
[ **Project** ](#-under-the-hood)

</div>

---

<div align="center">

## More than a chatbot.

Yuki is designed to feel like part of the community. He can hold conversations, remember useful context, understand media, explore the web, and interact with the server around him.

**Personality meets practical functionality.**

</div>

## What Yuki can do

<table>
<tr>
<td width="50%" valign="top">

### Natural conversations
Chat with Yuki through mentions, slash commands, or DMs. He can adapt his tone, use context, and keep a conversation flowing.

### Long-term memory
Recall useful details from previous conversations, maintain user preferences, and understand server-specific context.

### Personalization
User personas and server slang help Yuki communicate in a way that fits the people and communities he interacts with.

### Discord awareness
Understand accessible channels, server rules, roles, pinned messages, and relevant server information.

</td>
<td width="50%" valign="top">

### Media intelligence
Inspect image attachments, resize and convert images, and create image or GIF memes.

### Web search
Search the web and retrieve readable pages using configurable search providers and fallbacks.

### Server moderation
Apply configurable rule checks, detect common rule violations, and help notify the right staff.

### Built-in tools
Use application-managed skills for Discord information, memory, utilities, media, and more.

</td>
</tr>
</table>

## Talk to Yuki

| Where | How |
|:--|:--|
| **Mention** | `@Yuki AI` followed by your message |
| **Slash command** | `/yuki` |
| **Direct message** | Send Yuki a DM |
| **Natural trigger** | Start a server message with `yuki` |

DM availability depends on Discord's app installation and shared-server access.

## Memory & context

Yuki's memory is designed around the communities and people he interacts with.

- **Server-aware memory** keeps community context separated by server.
- **Personal memory** keeps DM context scoped to the individual user.
- **Searchable history** helps Yuki find relevant details from previous conversations.
- **User preferences** and learned context make conversations more consistent.
- **Privacy controls** let users manage whether Yuki remembers them.

### Your memory, your choice

| Command | What it does |
|:--|:--|
| `/memory show` | View the information Yuki has saved about you. |
| `/memory forget` | Remove saved memory and opt out of future learning. |
| `/memory resume` | Resume memory after opting out. |

Yuki's tools only read server channels the person asking can access. Deleted messages are removed from memory and edits are reflected. The application is designed not to store sensitive personal traits in learned notes.

<sub>Persistent memory is powered by Cloudflare D1 through the Yuki Memory Worker.</sub>

## Server moderation

Yuki can learn a server's rules and apply configurable checks to messages. Most detection is handled by local application logic rather than requiring an AI request for every message.

**Supported detection areas include:**

- Harassment and configured slur categories
- Profanity and configured word filters
- Links and invite links
- Personal information
- Mass mentions and spam
- Excessive caps

Staff can manage moderation settings, channel exemptions, rule annotations, word filters, and access controls through the dashboard.

<sub>Moderation checks are heuristic. They can make mistakes and should support, not replace, human staff judgment.</sub>

## Yuki Pilot

<div align="center">

### The control room.

**Yuki Pilot** is an owner-only, Discord-inspired interface for monitoring and manually operating Yuki.

</div>

Pilot brings together:

- Server and channel navigation
- Cached DM conversations and message history
- Attachment previews and reactions
- Runtime controls and selected feature settings
- A manual control mode with an expiring session lease

It is a custom control interface, not an official Discord client.

## Runtime & reliability

Yuki includes operational safeguards to make failures visible instead of silently pretending everything is fine.

| System | Purpose |
|:--|:--|
| **Health checks** | Report whether the service is responding. |
| **Diagnostics** | Expose protected operational status information. |
| **Provider monitoring** | Track Groq key availability, quotas, and rate limits. |
| **Retry handling** | Handle temporary provider and request failures. |
| **Maintenance state** | If reply handling critically fails, Yuki can show that he is down, switch to Do Not Disturb, and report that maintenance is underway. |
| **Recovery checks** | Probe for recovery before restoring normal presence. |

## Under the hood

Yuki combines an AI conversation layer with application-owned Python systems. The model can request an operation, but the application validates and executes the tool before returning a bounded result.

<div align="center">

| Layer | Technology |
|:--|:--|
| **Bot framework** | Python · discord.py |
| **AI inference** | Groq |
| **Persistent memory** | Cloudflare D1 · Yuki Memory Worker |
| **Web service** | aiohttp |
| **Control interface** | Dashboard · Yuki Pilot |
| **Testing** | pytest · pytest-asyncio |

</div>

### Project highlights

- Skill registry and validated tool execution
- Separate memory, moderation, and safety systems
- Discord OAuth dashboard
- Owner-only Pilot control plane
- Provider quota and rate-limit monitoring
- Automated tests for core bot and dashboard behavior

---

<div align="center">

## Yuki AI

**A little personality. A lot of capability.**

Built with care by **EXE Development**.

<sub>Thanks for checking out Yuki.</sub>

</div>


## Service URL configuration

Set `YUKI_SERVICE_URL` to the public base URL of the main Yuki Discord bot service, without a trailing slash. The same variable is available to the YAI bot and YAI-Cloud services. When the Render URL changes, update it in both Render services and set the GitHub repository variable `YUKI_SERVICE_URL` so the keep-awake workflow pings the new `/health` endpoint. The workflow retains the previous URL as a fallback until that repository variable is set.

YAI-Cloud's `PUBLIC_URL` is separate: it is the public URL of the Cloud app itself and is used for its Discord OAuth callback.
