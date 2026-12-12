<div align="center">

# Yuki AI

**A Discord companion with memory, tools, moderation, and its own control room.**

Python · discord.py · Groq · Cloudflare D1 · aiohttp

[Features](#features) · [Getting started](#getting-started) · [Configuration](#configuration) · [Architecture](#project-structure)

<img src="Media/thinking.gif" width="88" alt="Yuki thinking">

</div>

---

## Overview

Yuki is an AI-powered Discord bot designed to feel like a familiar member of a community, not just a command interface. He can hold conversations, remember useful context, understand images, search the web, work with server information, and adapt his replies to individual users.

The project combines an AI conversation layer with ordinary Python code that performs the actual work. Permissions, moderation checks, tool execution, memory access, and operational safeguards are handled by the application rather than left entirely to the model.

## Features

| Area | What Yuki can do |
| --- | --- |
| **Conversation** | Respond to mentions, \`/yuki\`, and direct messages. |
| **Long-term memory** | Recall past messages, maintain per-user notes and server context, and respect memory opt-outs. |
| **Personalization** | Save per-user personas and learn server-specific slang. |
| **Discord awareness** | Read accessible channels, rules, pinned messages, roles, member information, and server details. |
| **Media** | Understand image attachments, resize and convert images, and create image/GIF memes. |
| **Web** | Search the web and retrieve readable pages, with configurable search providers and fallbacks. |
| **Moderation** | Apply configurable rule checks, detect spam and other rule categories, and notify the appropriate staff. |
| **Control dashboard** | Configure server behavior through Discord OAuth sign-in. |
| **Yuki Pilot** | An owner-only, Discord-inspired control interface for monitoring and manually operating Yuki. |
| **Operations** | Health checks, key status, runtime diagnostics, retry handling, and automatic maintenance mode after repeated reply failures. |

## Talking to Yuki

- **Mention:** \`@Yuki AI what are the server rules?\`
- **Slash command:** \`/yuki question: what are the server rules?\`
- **Direct message:** Send Yuki a DM.
- **Natural trigger:** Start a server message with \`yuki\`.

DM availability depends on Discord installation and shared-server/app access.

## Memory and privacy

Yuki's memory is separated by server. Direct-message memory is scoped to the individual user, so one person's private conversation context is not shared with another person.

The memory layer supports searchable message history, learned user profiles, server context, facts, moderation metadata, and opt-outs. Users can manage their own memory with:

- \`/memory show\` — view the information Yuki has saved about them.
- \`/memory forget\` — remove their saved memory and opt out of future learning.
- \`/memory resume\` — resume memory after opting out.

Yuki's tools only read server channels that the person asking can access. Deleted messages are removed from memory and edits are reflected. The application is designed not to store sensitive personal traits in learned notes.

**Storage:** Cloudflare D1 is the current persistent-memory backend, accessed through the Yuki Memory Worker. Configure \`YUKI_MEMORY_URL\` and \`YUKI_MEMORY_API_KEY\`. A legacy PostgreSQL connection through \`DATABASE_URL\` remains available as a compatibility fallback.

## Moderation

Yuki can learn a server's rules and apply configurable checks to messages. Most detection is performed by local code and does not require an AI request. The model is used for limited tasks such as interpreting rule text and wording a reminder.

Supported checks include configured slur and harassment categories, profanity, links and invites, personal information, mass mentions, spam, and excessive caps. Detection is heuristic; it is not a guarantee that every violation or context will be understood correctly.

Server owners and authorized staff manage moderation settings, channel exemptions, rule annotations, word filters, staff access, and related behavior in the dashboard. Diagnostic commands include \`/mod status\`, \`/mod test\`, and \`/mod refresh\`.

## Tools and capabilities

Yuki selects from a registry of application-owned skills. The model requests an operation; the Python application validates and executes it, then returns a bounded result.

Available skill areas include:

- **Discord:** rules, channels, roles, pinned messages, server information, and user information.
- **Memory:** search previous messages and recall saved context.
- **Media:** image inspection, conversion, resizing, and meme creation.
- **Web:** search and page retrieval.
- **Utilities:** calculations and current time.
- **Personas and about:** user preferences, version information, and feature explanations.

A restricted Python fallback is available only when explicitly enabled. It is disabled by default and should not be treated as a security boundary against a determined attacker. Run Yuki in an appropriately isolated environment and do not expose valuable files or credentials to the process.

## Dashboard and Pilot

### Server dashboard

The dashboard is served by the bot's web process at \`/dashboard\`. Staff sign in through Discord OAuth and can configure the servers where Yuki is installed and where they have the required access.

### Yuki Pilot

Open \`/pilot\` on the same service. Pilot uses the \`KEYS_PAGE_TOKEN\` password and an HttpOnly session cookie. Manual mode is owner-only and uses a short renewable lease: if the session disconnects or the lease expires, normal automatic operation resumes.

Pilot includes server and channel navigation, cached DM conversations, message history, attachment previews, reactions, and controls for selected runtime features. It is a custom control interface, not an official Discord client.

## Getting started

### Requirements

- Python 3.11
- A Discord application and bot token
- A Groq API key
- Cloudflare D1 and a deployed Yuki Memory Worker, or a legacy PostgreSQL database
- The required Discord intents and installation scopes

### 1. Clone and install

~~~bash
git clone https://github.com/Hydra210/YAI.git
cd YAI
python -m venv .venv
~~~

Activate the virtual environment, then install dependencies:

~~~bash
# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
~~~

### 2. Configure environment variables

Copy the example file and fill in the required values:

~~~bash
cp .env.example .env
~~~

At minimum, configure:

- \`DISCORD_TOKEN\`
- \`GROQ_API_KEY\` or \`GROQ_API_KEYS\`
- \`YUKI_MEMORY_URL\` and \`YUKI_MEMORY_API_KEY\` for the Cloudflare D1 Worker

See [Configuration](#configuration) for optional integrations.

### 3. Configure the Discord application

In the Discord Developer Portal:

1. Create an application and add a bot.
2. Enable **Message Content Intent** and **Server Members Intent**. Enable any other privileged intents required by the features you use.
3. Under **Installation**, enable Guild Install and User Install as needed.
4. Include the \`bot\` and \`applications.commands\` scopes for server installation.
5. Grant only the permissions the bot needs for the features you enable.

### 4. Start Yuki

~~~bash
python bot.py
~~~

The service exposes a health endpoint at \`/health\`. Keep a single active bot instance unless the application is deliberately adapted for multi-instance coordination.

## Configuration

The complete environment surface is larger than the example file. The following are the main deployment settings; optional features have additional tuning variables in their respective modules.

| Variable | Required | Purpose |
| --- | --- | --- |
| \`DISCORD_TOKEN\` | Yes | Discord bot token. |
| \`GROQ_API_KEY\` | Yes* | A single Groq API key. |
| \`GROQ_API_KEYS\` | Yes* | Comma-separated Groq keys for multi-account capacity. |
| \`GROQ_MODEL\` | No | Chat model; defaults to \`openai/gpt-oss-120b\`. |
| \`YUKI_MEMORY_URL\` | Yes** | HTTPS endpoint for the Yuki Memory Worker. |
| \`YUKI_MEMORY_API_KEY\` | Yes** | Bearer credential for the memory Worker. |
| \`DATABASE_URL\` | No | Legacy PostgreSQL fallback when D1 Worker settings are absent. |
| \`DISCORD_CLIENT_ID\` | Dashboard | Discord OAuth application/client ID. |
| \`DISCORD_CLIENT_SECRET\` | Dashboard | Discord OAuth client secret. |
| \`DISCORD_REDIRECT_URI\` | Dashboard | Exact OAuth callback URL ending in \`/dashboard/callback\`. |
| \`KEYS_PAGE_TOKEN\` | Pilot / key management | Password protecting key management and Pilot sign-in. |
| \`OWNER_ID\` | Recommended | Discord user ID of the bot owner. |
| \`TAVILY_API_KEY\` | Optional | Preferred web-search provider. |
| \`SERPER_API_KEY\` | Optional | Google search through Serper. |
| \`BRAVE_API_KEY\` | Optional | Brave Search provider. |
| \`SEARXNG_URL\` | Optional | SearXNG search instance. |
| \`ENABLE_RUN_PYTHON\` | Optional | Enables the restricted Python fallback; off by default. |
| \`RUN_PYTHON_OWNER_ONLY\` | Optional | Restricts that fallback to the configured owner. |

\* Configure at least one Groq key.  
\** Required for the current Cloudflare D1 setup. Use \`DATABASE_URL\` only for the legacy fallback.

### Discord OAuth dashboard setup

1. Register \`https://<your-service>/dashboard/callback\` in the Discord application's OAuth2 redirect URLs.
2. Set \`DISCORD_CLIENT_ID\`, \`DISCORD_CLIENT_SECRET\`, and \`DISCORD_REDIRECT_URI\` in the service environment.
3. Make sure the redirect URI matches exactly, including the path.
4. Restart the service and open \`https://<your-service>/dashboard\`.

For local development, register \`http://localhost:10000/dashboard/callback\` and set that exact value as \`DISCORD_REDIRECT_URI\`.

## Deploying to Render

The repository includes a \`render.yaml\` Blueprint.

1. Push the repository to GitHub.
2. Create a Render Web Service from the repository or deploy the Blueprint.
3. Set the required secrets and service environment variables in Render.
4. Use \`pip install -r requirements.txt\` as the build command.
5. Use \`python bot.py\` as the start command.
6. Confirm that \`/health\` returns successfully and check the service logs.

Do not commit real tokens, API keys, OAuth secrets, or database credentials.

## Runtime and diagnostics

Yuki includes several operational endpoints:

| Path | Purpose |
| --- | --- |
| \`/health\` | Lightweight service health check. |
| \`/keys\` | Groq key status page. |
| \`/keys.json\` | Key status data. |
| \`/diagnostics.json\` | Protected runtime diagnostics. |
| \`/dashboard\` | Discord OAuth server dashboard. |
| \`/pilot\` | Owner-only control interface. |

The key status page can make real provider requests when checking keys. Protect it with \`KEYS_PAGE_TOKEN\`. Diagnostics are protected and are designed to report operational metadata rather than message contents, prompts, or credentials.

After repeated conversational reply failures, Yuki can automatically enter a visible maintenance state and Do Not Disturb mode. A recovery probe checks whether the reply service has recovered before restoring normal presence.

## Project structure

~~~text
YAI/
├── .github/workflows/       # Automated test workflows
├── Media/                   # Runtime status animations
├── fonts/                   # Bundled meme font and license
├── tests/                   # Automated tests
├── web/
│   ├── pilot-ui-src/        # Pilot UI source
│   └── ...                  # Dashboard, keys, and built Pilot assets
├── about.py                 # Version, changelog, and feature notes
├── bot.py                   # Discord bot and service entry point
├── memory.py                # Persistent memory operations
├── d1db.py                  # Cloudflare D1 / legacy DB adapter
├── skills.py                # Skill registry and implementations
├── tool_runtime.py          # Validated native tool execution
├── moderation.py            # Rules and moderation logic
├── dashboard_auth.py        # Discord OAuth dashboard
├── pilot_control.py         # Owner-only Pilot control plane
├── diagnostics.py            # Runtime diagnostics and outage state
├── groq_monitor.py           # Provider quota and rate-limit tracking
├── groq_orchestrator.py      # Parallel task orchestration
├── render.yaml               # Render deployment Blueprint
├── requirements.txt          # Python dependencies
└── .env.example              # Environment variable template
~~~

## Development

Run the test suite with:

~~~bash
python -m pip install pytest pytest-asyncio
python -m pytest -q
~~~

The repository includes focused tests for dashboard authentication and settings, diagnostics, Discord startup, Groq handling, Pilot controls, slash-command exposure, tool execution, and voice behavior.

When adding a feature, update the relevant tests and keep \`about.py\` current. That file provides Yuki's version, release notes, and the feature information used by his own \`/about\` responses.

## License and credits

See the repository and bundled font license files for applicable licensing information. The bundled Anton font is accompanied by its OFL license in \`fonts/OFL.txt\`.

---

<div align="center">

**Yuki AI** · Built by EXE Development

</div>
