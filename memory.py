
import copy
import json
import logging
import re
import threading
import time
from typing import Any

from d1db import Binary, RealDictCursor, connect

log = logging.getLogger("yuki.memory")

MAX_CHARS = 500

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "you", "your", "was", "were", "are", "but", "not",
    "have", "has", "had", "what", "when", "where", "who", "why", "how", "did", "does", "say", "said",
    "says", "about", "yuki", "from", "they", "them", "their", "its", "can", "could", "would", "should",
    "will", "just", "like", "know", "remember", "tell", "told", "ago", "earlier", "before", "last",
    "time", "any", "some", "there", "here", "then", "than", "too", "very", "got", "get", "his", "her",
    "him", "she", "out", "all", "one", "yes", "yeah", "lol", "lmao", "bro", "dude", "ever",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id         BIGINT PRIMARY KEY,
    scope      BIGINT   NOT NULL,
    channel_id BIGINT   NOT NULL,
    user_id    BIGINT   NOT NULL,
    author     TEXT     NOT NULL,
    content    TEXT     NOT NULL,
    ts         BIGINT   NOT NULL,
    is_bot     SMALLINT NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_messages_channel ON messages(channel_id, id);
CREATE INDEX IF NOT EXISTS idx_messages_user    ON messages(scope, user_id, id);
CREATE INDEX IF NOT EXISTS idx_messages_ts      ON messages(ts);
CREATE INDEX IF NOT EXISTS idx_messages_fts     ON messages USING GIN (to_tsvector('simple', content));

CREATE TABLE IF NOT EXISTS profiles (
    scope    BIGINT NOT NULL,
    user_id  BIGINT NOT NULL,
    name     TEXT   NOT NULL DEFAULT '',
    username TEXT   NOT NULL DEFAULT '',
    notes    TEXT   NOT NULL DEFAULT '[]',
    style    TEXT   NOT NULL DEFAULT '',
    tier     TEXT   NOT NULL DEFAULT '',
    top_role TEXT   NOT NULL DEFAULT '',
    pending  INTEGER NOT NULL DEFAULT 0,
    updated  BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (scope, user_id)
);

CREATE TABLE IF NOT EXISTS scopes (
    scope   BIGINT PRIMARY KEY,
    vibe    TEXT   NOT NULL DEFAULT '{}',
    topics  TEXT   NOT NULL DEFAULT '[]',
    pending INTEGER NOT NULL DEFAULT 0,
    updated BIGINT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS mood_states (
    scope   BIGINT PRIMARY KEY,
    state   TEXT NOT NULL DEFAULT '{}',
    updated BIGINT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS facts (
    scope   BIGINT NOT NULL,
    key     TEXT   NOT NULL,
    value   TEXT   NOT NULL,
    updated BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (scope, key)
);

CREATE TABLE IF NOT EXISTS mod_log (
    id         BIGSERIAL PRIMARY KEY,
    scope      BIGINT NOT NULL,
    user_id    BIGINT NOT NULL,
    category   TEXT   NOT NULL,
    rule_n     INTEGER,
    channel_id BIGINT,
    message_id BIGINT,
    ts         BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mod_log_user ON mod_log(scope, user_id, ts);

CREATE TABLE IF NOT EXISTS optouts (
    user_id BIGINT PRIMARY KEY
);

-- Explicitly saved personal notes shared by the Discord bot and Yuki Cloud.
CREATE TABLE IF NOT EXISTS yuki_personal_memories (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    content TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'discord',
    created_at BIGINT NOT NULL,
    updated_at BIGINT NOT NULL,
    UNIQUE(user_id, content)
);
CREATE INDEX IF NOT EXISTS yuki_personal_memories_user ON yuki_personal_memories(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS yuki_temp_files (
 id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL UNIQUE, filename TEXT NOT NULL,
 content_type TEXT NOT NULL DEFAULT 'application/octet-stream', data BYTEA NOT NULL,
 created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL
);
DELETE FROM yuki_temp_files older USING yuki_temp_files newer
WHERE older.user_id = newer.user_id AND older.id < newer.id;
CREATE UNIQUE INDEX IF NOT EXISTS yuki_temp_files_one_per_user ON yuki_temp_files(user_id);
CREATE INDEX IF NOT EXISTS yuki_temp_files_expiry ON yuki_temp_files(expires_at);
"""


def _json(raw, default):
    try:
        return json.loads(raw) if raw else default
    except (json.JSONDecodeError, TypeError):
        return default


class FactConflictError(ValueError):
    pass


def _same_json(left, right):
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


class Memory:
    def __init__(self, database_url: str = '', retention_days: int = 0, pool_max: int = 5):
        self.retention_days = 0
        self.optouts = {r['user_id'] for r in self._do(self._fetch('SELECT user_id FROM optouts'))}
        self.fast: dict[int, dict[str, Any]] = {}
        self._fast_write_lock = threading.RLock()
        for r in self._do(self._fetch('SELECT scope, key, value FROM facts')):
            self.fast.setdefault(r['scope'], {})[r['key']] = _json(r['value'], None)
        log.info('memory ready on Cloudflare D1 (%d opt-outs, fast memory for %d servers)', len(self.optouts), len(self.fast))

    def _do(self, work, retries: int = 1):
        last = None
        for attempt in range(retries + 1):
            try:
                with connect() as conn:
                    with conn.cursor(cursor_factory=RealDictCursor) as cur:
                        result = work(cur)
                    conn.commit()
                    return result
            except Exception as exc:
                last = exc
                if attempt >= retries:
                    raise
                log.warning('Cloudflare D1 request failed (%s), retrying', type(exc).__name__)
        raise RuntimeError('Cloudflare D1 request failed: ' + str(last))
    @staticmethod
    def _fetch(sql, args=()):
        def work(cur):
            cur.execute(sql, args)
            return cur.fetchall()

        return work

    def _all(self, sql, args=()):
        return [dict(r) for r in self._do(self._fetch(sql, args))]

    def _one(self, sql, args=()):
        rows = self._do(self._fetch(sql, args))
        return dict(rows[0]) if rows else None

    def _exec(self, sql, args=()) -> int:
        def work(cur):
            cur.execute(sql, args)
            return cur.rowcount

        return self._do(work)


    def add_message(
        self, msg_id, scope, channel_id, user_id, author, content, is_bot=False,
        tier="", top_role="", username="",
    ) -> bool:
        content = (content or "").strip()[:MAX_CHARS].replace("\x00", "")
        if not content:
            return False
        if not is_bot and user_id in self.optouts:
            return False
        now = int(time.time())

        def work(cur):
            cur.execute(
                "INSERT INTO messages(id, scope, channel_id, user_id, author, content, ts, is_bot) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                (msg_id, scope, channel_id, user_id, author, content, now, int(is_bot)),
            )
            if cur.rowcount and not is_bot:
                cur.execute(
                    "INSERT INTO profiles(scope, user_id, name, username, tier, top_role, pending) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 1) "
                    "ON CONFLICT (scope, user_id) DO UPDATE SET "
                    " name = EXCLUDED.name, pending = profiles.pending + 1, "
                    " username = CASE WHEN EXCLUDED.username <> '' THEN EXCLUDED.username ELSE profiles.username END, "
                    " tier = CASE WHEN EXCLUDED.tier <> '' THEN EXCLUDED.tier ELSE profiles.tier END, "
                    " top_role = CASE WHEN EXCLUDED.tier <> '' THEN EXCLUDED.top_role ELSE profiles.top_role END",
                    (scope, user_id, author, username or "", tier or "", top_role or ""),
                )
                if scope > 0:
                    cur.execute(
                        "INSERT INTO scopes(scope, pending) VALUES (%s, 1) "
                        "ON CONFLICT (scope) DO UPDATE SET pending = scopes.pending + 1",
                        (scope,),
                    )

        self._do(work)
        return True

    def edit_message(self, msg_id, content):
        content = (content or "").strip()[:MAX_CHARS].replace("\x00", "")
        if content:
            self._exec("UPDATE messages SET content = %s WHERE id = %s", (content, msg_id))

    def delete_message(self, msg_id):
        self._exec("DELETE FROM messages WHERE id = %s", (msg_id,))

    def recent(self, channel_id, limit=15) -> list:
        rows = self._all(
            "SELECT id, user_id, author, content, ts, is_bot FROM messages "
            "WHERE channel_id = %s ORDER BY id DESC LIMIT %s",
            (channel_id, limit),
        )
        return list(reversed(rows))

    def user_messages(self, scope, user_id, limit=10) -> list:
        return self._all(
            "SELECT id, channel_id, author, content, ts FROM messages "
            "WHERE scope = %s AND user_id = %s AND is_bot = 0 ORDER BY id DESC LIMIT %s",
            (scope, user_id, limit),
        )

    def scope_sample(self, scope, limit=60) -> list:
        rows = self._all(
            "SELECT channel_id, author, content FROM messages WHERE scope = %s AND is_bot = 0 ORDER BY id DESC LIMIT %s",
            (scope, limit),
        )
        return list(reversed(rows))


    @staticmethod
    def _stem(w: str) -> str:
        for suf in ("ing", "ed", "es", "s"):
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                return w[: -len(suf)]
        return w

    @staticmethod
    def _terms(query: str) -> list:
        out = []
        for w in re.findall(r"[^\W_]{3,}", (query or "").lower()):
            if w not in STOPWORDS and w not in out:
                out.append(w)
        return out[:8]

    def search(
        self, scope, query, limit=8, *, user_id=None, channel_id=None, since=None, until=None, allow=None
    ) -> list:
        if allow is not None and not allow:
            return []
        terms = self._terms(query)
        filt, args = ["m.scope = %s", "m.is_bot = 0"], [scope]
        if user_id is not None:
            filt.append("m.user_id = %s")
            args.append(user_id)
        if channel_id is not None:
            filt.append("m.channel_id = %s")
            args.append(channel_id)
        if since is not None:
            filt.append("m.ts >= %s")
            args.append(since)
        if until is not None:
            filt.append("m.ts <= %s")
            args.append(until)
        if allow is not None:
            filt.append("m.channel_id = ANY(%s::bigint[])")
            args.append(list(allow))
        where = " AND ".join(filt)
        cols = "m.id, m.channel_id, m.user_id, m.author, m.content, m.ts"
        try:
            if not terms:
                if len(filt) == 2:
                    return []
                return self._all(f'SELECT {cols} FROM messages m WHERE {where} ORDER BY m.id DESC LIMIT %s', (*args, limit))
            where += ' AND (' + ' OR '.join('lower(m.content) LIKE %s' for _ in terms) + ')'
            args.extend(f'%{term.lower()}%' for term in terms)
            return self._all(f'SELECT {cols} FROM messages m WHERE {where} ORDER BY m.id DESC LIMIT %s', (*args, limit))
        except Exception:
            log.exception('memory search failed')
            return []
    def find_user(self, scope, name, limit=5, exact=False) -> list:
        n = (name or "").strip().lstrip("@").lower()
        if not n:
            return []
        rows = self._all(
            "SELECT user_id, name FROM profiles WHERE scope = %s AND (lower(name) = %s OR lower(username) = %s) "
            "LIMIT %s",
            (scope, n, n, limit),
        )
        if rows or exact:
            return rows
        like = n.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return self._all(
            "SELECT user_id, name FROM profiles WHERE scope = %s AND (lower(name) LIKE %s OR lower(username) LIKE %s) "
            "ORDER BY updated DESC, pending DESC LIMIT %s",
            (scope, f"%{like}%", f"%{like}%", limit),
        )

    def around(self, msg_id, before=3, after=3):
        base = self._one(
            "SELECT id, scope, channel_id, author, content, ts FROM messages WHERE id = %s", (msg_id,)
        )
        if not base:
            return None
        prev = self._all(
            "SELECT id, author, content, ts FROM messages WHERE channel_id = %s AND id < %s "
            "ORDER BY id DESC LIMIT %s",
            (base["channel_id"], msg_id, before),
        )
        nxt = self._all(
            "SELECT id, author, content, ts FROM messages WHERE channel_id = %s AND id > %s "
            "ORDER BY id ASC LIMIT %s",
            (base["channel_id"], msg_id, after),
        )
        rows = list(reversed(prev)) + [base] + nxt
        return {"scope": base["scope"], "channel_id": base["channel_id"], "rows": rows}


    def get_profile(self, scope, user_id):
        row = self._one(
            "SELECT name, notes, style, tier, top_role FROM profiles WHERE scope = %s AND user_id = %s",
            (scope, user_id),
        )
        if not row:
            return None
        row["notes"] = _json(row["notes"], [])
        return row

    def next_profile_job(self, min_pending, priority_ids=None, priority_min=None):
        pids = list(priority_ids or [])
        pmin = priority_min if priority_min is not None else min_pending
        row = self._one(
            "SELECT scope, user_id, name, notes, style, pending FROM profiles "
            "WHERE pending >= %s OR (user_id = ANY(%s::bigint[]) AND pending >= %s) "
            "ORDER BY (user_id = ANY(%s::bigint[])) DESC, pending DESC LIMIT 1",
            (min_pending, pids, pmin, pids),
        )
        if not row:
            return None
        row["notes"] = _json(row["notes"], [])
        return row

    def save_profile(self, scope, user_id, notes=None, style=None):
        if notes is not None and style is not None:
            self._exec(
                "UPDATE profiles SET notes = %s, style = %s, pending = 0, updated = %s "
                "WHERE scope = %s AND user_id = %s",
                (json.dumps(notes), style, int(time.time()), scope, user_id),
            )
        else:
            self._exec("UPDATE profiles SET pending = 0 WHERE scope = %s AND user_id = %s", (scope, user_id))


    def get_vibe(self, scope) -> dict:
        row = self._one("SELECT vibe, topics FROM scopes WHERE scope = %s", (scope,))
        if not row:
            return {}
        vibe = _json(row["vibe"], {})
        vibe["topics"] = _json(row.get("topics"), [])
        return vibe

    def next_scope_job(self, min_pending):
        row = self._one(
            "SELECT scope, vibe, topics, pending FROM scopes WHERE pending >= %s ORDER BY pending DESC LIMIT 1",
            (min_pending,),
        )
        if not row:
            return None
        row["vibe"] = _json(row["vibe"], {})
        row["topics"] = _json(row.get("topics"), [])
        row["vibe"]["topics"] = row["topics"]
        return row

    def save_vibe(self, scope, vibe=None):
        if vibe is not None:
            topics = vibe.get("topics", []) if isinstance(vibe, dict) else []
            core = {k: v for k, v in vibe.items() if k != "topics"} if isinstance(vibe, dict) else {}
            self._exec(
                "UPDATE scopes SET vibe = %s, topics = %s, pending = 0, updated = %s WHERE scope = %s",
                (json.dumps(core), json.dumps(topics), int(time.time()), scope),
            )
        else:
            self._exec("UPDATE scopes SET pending = 0 WHERE scope = %s", (scope,))


    _MOOD_DEFAULTS = {
        "happiness": 0, "annoyance": 0, "excitement": 0,
        "embarrassment": 0, "curiosity": 15, "energy": 70,
    }

    def get_mood(self, scope) -> dict:
        now = int(time.time())
        row = self._one("SELECT state, updated FROM mood_states WHERE scope = %s", (scope,))
        state = dict(self._MOOD_DEFAULTS)
        if row:
            state.update(_json(row.get("state"), {}))
            elapsed_hours = max(0, now - int(row.get("updated") or now)) / 3600
            settle = min(30, elapsed_hours * 2.0)
            for key in ("happiness", "annoyance", "excitement", "embarrassment"):
                value = float(state.get(key, 0))
                state[key] = round(value - min(abs(value), settle) * (1 if value > 0 else -1))
            state["energy"] = round(max(20, min(100, float(state.get("energy", 70)) + min(20, elapsed_hours * 1.5))))
            self.save_mood(scope, state, now=now)
        return state

    def save_mood(self, scope, state: dict, now=None):
        clean = {}
        for key, default in self._MOOD_DEFAULTS.items():
            try:
                value = int(state.get(key, default))
                clean[key] = max(0, min(100, value)) if key in ("curiosity", "energy") else max(-100, min(100, value))
            except (TypeError, ValueError):
                clean[key] = default
        self._exec(
            "INSERT INTO mood_states(scope, state, updated) VALUES (%s, %s, %s) "
            "ON CONFLICT (scope) DO UPDATE SET state = EXCLUDED.state, updated = EXCLUDED.updated",
            (scope, json.dumps(clean), int(now or time.time())),
        )

    def adjust_mood(self, scope, changes: dict):
        state = self.get_mood(scope)
        for key, delta in changes.items():
            if key in state:
                try:
                    state[key] = max(-100, min(100, int(state[key]) + int(delta)))
                except (TypeError, ValueError):
                    continue
        self.save_mood(scope, state)
        return state


    def fast_get(self, scope, key, default=None):
        return self.fast.get(scope, {}).get(key, default)

    def fast_all(self, scope) -> dict:
        return dict(self.fast.get(scope, {}))

    @staticmethod
    def _lock_facts_scope(cur, scope):
        return None

    def fast_set(self, scope, key, value):
        encoded = json.dumps(value)
        detached = json.loads(encoded)
        with self._fast_write_lock:
            def work(cur):
                self._lock_facts_scope(cur, scope)
                cur.execute(
                    "INSERT INTO facts(scope, key, value, updated) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (scope, key) DO UPDATE SET value = EXCLUDED.value, updated = EXCLUDED.updated",
                    (scope, key, encoded, int(time.time())),
                )
            self._do(work, retries=0)
            self.fast[scope] = {**self.fast.get(scope, {}), key: detached}

    def fast_merge(self, scope, key, patch, default=None):
        if not isinstance(patch, dict):
            raise ValueError("A mapping patch is required.")
        encoded_patch = json.dumps(patch)
        clean_patch = json.loads(encoded_patch)
        with self._fast_write_lock:
            def work(cur):
                self._lock_facts_scope(cur, scope)
                cur.execute("SELECT value FROM facts WHERE scope = %s AND key = %s FOR UPDATE", (scope, key))
                row = cur.fetchone()
                current = json.loads(row["value"]) if row else copy.deepcopy(default)
                if not isinstance(current, dict):
                    raise ValueError(f"Saved {key} is not a mapping; refusing to overwrite it.")
                updated = {**current, **clean_patch}
                encoded = json.dumps(updated)
                cur.execute(
                    "INSERT INTO facts(scope, key, value, updated) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (scope, key) DO UPDATE SET value = EXCLUDED.value, updated = EXCLUDED.updated",
                    (scope, key, encoded, int(time.time())),
                )
                return encoded
            encoded = self._do(work, retries=0)
            detached = json.loads(encoded)
            self.fast[scope] = {**self.fast.get(scope, {}), key: detached}
            return copy.deepcopy(detached)

    def fast_delete(self, scope, key):
        with self._fast_write_lock:
            def work(cur):
                self._lock_facts_scope(cur, scope)
                cur.execute("DELETE FROM facts WHERE scope = %s AND key = %s", (scope, key))
            self._do(work, retries=0)
            updated = dict(self.fast.get(scope, {}))
            updated.pop(key, None)
            self.fast[scope] = updated

    def fast_compare_and_update(self, scope, expected, updates):
        if not isinstance(expected, dict) or not isinstance(updates, dict) or not set(updates) <= set(expected):
            raise ValueError("Fact updates require an expected value for each key.")
        if any(not isinstance(k, str) or not isinstance(v, (tuple, list)) or len(v) != 2 or type(v[0]) is not bool
               for k, v in expected.items()):
            raise ValueError("Invalid fact baseline.")
        expected = copy.deepcopy(expected)
        encoded = {key: json.dumps(value) for key, value in updates.items()}
        detached = {key: json.loads(value) for key, value in encoded.items()}
        with self._fast_write_lock:
            cached = self.fast.get(scope, {})
            for key, (present, old) in expected.items():
                if (key in cached) != present or (present and not _same_json(cached[key], old)):
                    raise FactConflictError("Settings changed while saving; refresh and try again.")

            def work(cur):
                self._lock_facts_scope(cur, scope)
                cur.execute("SELECT key, value FROM facts WHERE scope = %s AND key = ANY(%s) FOR UPDATE",
                            (scope, list(expected)))
                rows = {row["key"]: json.loads(row["value"]) for row in cur.fetchall()}
                for key, (present, old) in expected.items():
                    if (key in rows) != present or (present and not _same_json(rows[key], old)):
                        raise FactConflictError("Settings changed while saving; refresh and try again.")
                now = int(time.time())
                for key, value in encoded.items():
                    if expected[key][0]:
                        cur.execute("UPDATE facts SET value = %s, updated = %s WHERE scope = %s AND key = %s",
                                    (value, now, scope, key))
                    else:
                        cur.execute("INSERT INTO facts(scope, key, value, updated) VALUES (%s, %s, %s, %s) "
                                    "ON CONFLICT (scope, key) DO NOTHING", (scope, key, value, now))
                    if cur.rowcount != 1:
                        raise FactConflictError("Settings changed while saving; refresh and try again.")
            self._do(work, retries=0)
            self.fast[scope] = {**self.fast.get(scope, {}), **detached}


    def log_violation(self, scope, user_id, category, rule_n, channel_id, message_id):
        self._exec(
            "INSERT INTO mod_log(scope, user_id, category, rule_n, channel_id, message_id, ts) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (scope, user_id, category, rule_n, channel_id, message_id, int(time.time())),
        )

    def violation_count(self, scope, user_id, within_s=86400) -> int:
        row = self._one(
            "SELECT COUNT(*) AS c FROM mod_log WHERE scope = %s AND user_id = %s AND ts >= %s",
            (scope, user_id, int(time.time()) - within_s),
        )
        return int(row["c"]) if row else 0


    def forget_user(self, user_id) -> int:

        def work(cur):
            cur.execute("DELETE FROM messages WHERE user_id = %s AND is_bot = 0", (user_id,))
            n = cur.rowcount
            cur.execute("DELETE FROM messages WHERE scope = %s", (-user_id,))
            cur.execute("DELETE FROM profiles WHERE user_id = %s", (user_id,))
            cur.execute("DELETE FROM yuki_personal_memories WHERE user_id = %s", (user_id,))
            cur.execute("INSERT INTO optouts(user_id) VALUES (%s) ON CONFLICT DO NOTHING", (user_id,))
            return n

        n = self._do(work)
        self.optouts.add(user_id)
        return n

    def resume_user(self, user_id):
        self._exec("DELETE FROM optouts WHERE user_id = %s", (user_id,))
        self.optouts.discard(user_id)

    def user_stats(self, scope, user_id) -> dict:
        row = self._one(
            "SELECT COUNT(*) AS c FROM messages WHERE scope = %s AND user_id = %s AND is_bot = 0",
            (scope, user_id),
        )
        return {"messages": int(row["c"]) if row else 0, "opted_out": user_id in self.optouts}


    def personal_memories(self, user_id, limit=50) -> list:
        rows = self._do(self._fetch(
            "SELECT id, content, source, created_at, updated_at FROM yuki_personal_memories "
            "WHERE user_id = %s ORDER BY updated_at DESC LIMIT %s", (int(user_id), max(1, min(int(limit), 100)))
        ))
        return rows

    def add_personal_memory(self, user_id, content, source="discord") -> dict:
        content = str(content or "").strip()
        if not content or len(content) > 1000:
            raise ValueError("personal memory must contain 1-1000 characters")
        timestamp = int(time.time())
        row = self._one(
            "INSERT INTO yuki_personal_memories(user_id, content, source, created_at, updated_at) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT(user_id, content) "
            "DO UPDATE SET updated_at = EXCLUDED.updated_at RETURNING id, content, source, created_at, updated_at",
            (int(user_id), content, str(source or "discord")[:40], timestamp, timestamp),
        )
        return row or {}

    def delete_personal_memory(self, user_id, content) -> int:
        return self._exec(
            "DELETE FROM yuki_personal_memories WHERE user_id = %s AND lower(content) = lower(%s)",
            (int(user_id), str(content or "").strip()),
        )


    def ensure_groq_usage_schema(self):
        self._exec(
            "CREATE TABLE IF NOT EXISTS groq_usage_hourly ("
            " bucket_ts BIGINT PRIMARY KEY, tokens BIGINT NOT NULL DEFAULT 0, "
            " requests BIGINT NOT NULL DEFAULT 0)"
        )
        self._exec("CREATE INDEX IF NOT EXISTS idx_groq_usage_bucket ON groq_usage_hourly(bucket_ts)")
        self._exec("DELETE FROM groq_usage_hourly WHERE bucket_ts < %s", (int(time.time()) - 90 * 86400,))
        self._groq_usage_last_prune = int(time.time())

    def record_groq_usage(self, timestamp, tokens):
        now = int(timestamp)
        bucket = now - (now % 3600)
        self._exec(
            "INSERT INTO groq_usage_hourly(bucket_ts, tokens, requests) VALUES (%s, %s, 1) "
            "ON CONFLICT(bucket_ts) DO UPDATE SET tokens = groq_usage_hourly.tokens + EXCLUDED.tokens, "
            "requests = groq_usage_hourly.requests + 1",
            (bucket, max(0, int(tokens))),
        )
        if now - getattr(self, "_groq_usage_last_prune", 0) >= 3600:
            self._exec("DELETE FROM groq_usage_hourly WHERE bucket_ts < %s", (now - 90 * 86400,))
            self._groq_usage_last_prune = now

    def groq_usage_history(self, days=90):
        days = max(1, min(int(days), 90))
        now = int(time.time())
        since = now - days * 86400
        bucket_seconds = 3600 if days <= 1 else (21600 if days <= 7 else 86400)
        rows = self._all(
            "SELECT CAST(bucket_ts / %s AS INTEGER) * %s AS bucket_ts, "
            "SUM(tokens) AS tokens, SUM(requests) AS requests "
            "FROM groq_usage_hourly WHERE bucket_ts >= %s "
            "GROUP BY CAST(bucket_ts / %s AS INTEGER) "
            "ORDER BY bucket_ts ASC",
            (bucket_seconds, bucket_seconds, since, bucket_seconds),
        )
        totals = self._one(
            "SELECT COALESCE(SUM(tokens), 0) AS tokens, COALESCE(SUM(requests), 0) AS requests "
            "FROM groq_usage_hourly WHERE bucket_ts >= %s", (since,)
        ) or {}
        by_bucket = {int(row["bucket_ts"]): row for row in rows}
        first_bucket = since - (since % bucket_seconds)
        points = []
        for bucket in range(first_bucket, now + 1, bucket_seconds):
            row = by_bucket.get(bucket, {})
            points.append({
                "at": bucket,
                "tokens": int(row.get("tokens") or 0),
                "requests": int(row.get("requests") or 0),
            })
        return {
            "days": days,
            "bucket_seconds": bucket_seconds,
            "tokens": int(totals.get("tokens") or 0),
            "requests": int(totals.get("requests") or 0),
            "points": points,
        }

    def store_temp_file(self, user_id, filename, data, content_type="application/octet-stream"):
        now = int(time.time())
        row = self._one(
            "INSERT INTO yuki_temp_files(user_id, filename, content_type, data, created_at, expires_at) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (user_id) DO UPDATE SET filename = EXCLUDED.filename, "
            "content_type = EXCLUDED.content_type, data = EXCLUDED.data, "
            "created_at = EXCLUDED.created_at, expires_at = EXCLUDED.expires_at RETURNING id",
            (int(user_id), str(filename)[:255], str(content_type or "application/octet-stream")[:150],
             Binary(bytes(data)), now, now + 300),
        )
        return int(row["id"])

    def list_temp_files(self, user_id):
        return self._all(
            "SELECT id, filename, content_type, octet_length(data) AS size, created_at, expires_at "
            "FROM yuki_temp_files WHERE user_id = %s AND expires_at > %s",
            (int(user_id), int(time.time())),
        )

    def get_temp_file(self, user_id, file_id=None):
        now = int(time.time())
        if file_id is None:
            return self._one(
                "SELECT id, filename, content_type, data, created_at, expires_at FROM yuki_temp_files "
                "WHERE user_id = %s AND expires_at > %s", (int(user_id), now))
        return self._one(
            "SELECT id, filename, content_type, data, created_at, expires_at FROM yuki_temp_files "
            "WHERE user_id = %s AND id = %s AND expires_at > %s",
            (int(user_id), int(file_id), now))

    def update_temp_file(self, user_id, file_id, data):
        now = int(time.time())
        return self._exec(
            "UPDATE yuki_temp_files SET data = %s, expires_at = %s "
            "WHERE user_id = %s AND id = %s AND expires_at > %s",
            (Binary(bytes(data)), now + 300, int(user_id), int(file_id), now))

    def delete_temp_file(self, user_id, file_id=None):
        if file_id is None:
            return self._exec("DELETE FROM yuki_temp_files WHERE user_id = %s", (int(user_id),))
        return self._exec("DELETE FROM yuki_temp_files WHERE user_id = %s AND id = %s",
                          (int(user_id), int(file_id),))


    def prune(self) -> int:
        now = int(time.time())
        return self._exec('DELETE FROM yuki_temp_files WHERE expires_at <= %s', (now,))
