import os
import json
import random
import asyncio
import aiohttp
import discord
from discord.ext import commands
from datetime import datetime, time
import pytz

from ict_library import (
    GROW_BATCH,
    MENTORSHIP_CATEGORY,
    UNUSED_GROW_THRESHOLD,
    choose_concept,
    footer_text,
    is_duplicate_title,
    load_static_concepts,
    migrate_used_indices,
    next_gen_sequence,
    prepare_generated,
    validate_library,
)

_version = "smokesignals-ict-library-v2"

# ── Config ────────────────────────────────────────────────────────────────────
POST_DAYS = {0, 3}  # Monday=0, Thursday=3
POST_TIME = time(18, 0)  # 6:00 PM ET
TIMEZONE = pytz.timezone("America/New_York")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"  # current Groq production model; Llama 3.3 was removed

# ── Redis ─────────────────────────────────────────────────────────────────────
STATE_KEY = "smokesignals:state"
GENERATED_KEY = "smokesignals:generated"
_redis = None


def _grow_lock():
    """One lock per running loop so tests can call asyncio.run more than once."""
    loop = asyncio.get_running_loop()
    lock = getattr(loop, "_ict_grow_lock", None)
    if lock is None:
        lock = asyncio.Lock()
        loop._ict_grow_lock = lock
    return lock

CONCEPT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "concepts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string"},
                    "category": {"type": "string"},
                    "definition": {"type": "string"},
                    "how_to_use": {"type": "string"},
                    "nq_tip": {"type": "string"},
                    "timeframes": {"type": "string"},
                    "type": {"type": "string"},
                    "source": {"type": "string"},
                },
                "required": [
                    "title",
                    "category",
                    "definition",
                    "how_to_use",
                    "nq_tip",
                    "timeframes",
                    "type",
                    "source",
                ],
            },
        }
    },
    "required": ["concepts"],
}


def get_redis():
    global _redis
    if _redis is None:
        url = os.environ.get("REDIS_URL")
        if not url:
            raise RuntimeError("REDIS_URL is not set")
        import redis
        _redis = redis.from_url(url, decode_responses=True)
    return _redis


def load_state():
    raw = get_redis().get(STATE_KEY)
    state = json.loads(raw) if raw else {"used_indices": [], "last_post_date": None}
    had_flag = bool(state.get("indices_migrated"))
    previous_ids = list(state.get("used_ids") or [])
    had_count = "posted_count" in state
    state = migrate_used_indices(state, load_static_concepts())
    if not had_flag or previous_ids != state["used_ids"] or not had_count:
        if not had_flag and previous_ids != state["used_ids"]:
            print(f"[✓] Migrated {len(state['used_ids']) - len(previous_ids)} legacy used_indices into stable concept ids")
        elif not had_flag and state.get("used_indices"):
            print(f"[✓] Migrated legacy rotation onto {len(state['used_ids'])} stable concept ids")
        save_state(state)
    return state


def save_state(state):
    get_redis().set(STATE_KEY, json.dumps(state))


def load_generated():
    raw = get_redis().get(GENERATED_KEY)
    if not raw:
        return []
    data = json.loads(raw)
    return data if isinstance(data, list) else []


def save_generated(concepts):
    get_redis().set(GENERATED_KEY, json.dumps(concepts, ensure_ascii=False))


def combined_concepts():
    library = list(load_static_concepts())
    titles = [concept["title"] for concept in library]
    seen = {concept["id"] for concept in library}
    for concept in load_generated():
        concept_id = concept.get("id")
        title = concept.get("title", "")
        if not concept_id or concept_id in seen:
            continue
        if is_duplicate_title(title, titles):
            continue
        library.append(concept)
        seen.add(concept_id)
        titles.append(title)
    return library


def unused_concepts(library, state):
    used = set(state.get("used_ids") or [])
    return [concept for concept in library if concept.get("id") not in used]


def take_next_concept():
    """Select the next concept and advance the running count.

    Recycles only when nothing unused is left. That path is the last resort
    so a scheduled post still goes out. Callers should try auto-growth first.
    """
    state = load_state()
    library = combined_concepts()
    choice = choose_concept(library, state.get("used_ids") or [], random)
    if choice is None:
        why = ""
        if not os.environ.get("GROQ_API_KEY"):
            why = " GROQ_API_KEY is not set, so auto-growth could not run."
        print(
            "[!] NO UNUSED ICT CONCEPTS remain and auto-growth did not add any. "
            "Recycling the library as a last resort so the channel does not go silent. "
            "This is a fallback, not the normal rotation."
            + why
        )
        state["used_ids"] = []
        state["recycle_count"] = int(state.get("recycle_count") or 0) + 1
        choice = choose_concept(library, [], random)
        if choice is None:
            raise RuntimeError("ICT concept library is empty")
    used = list(state.get("used_ids") or [])
    used.append(choice["id"])
    state["used_ids"] = used
    state["posted_count"] = int(state.get("posted_count") or 0) + 1
    state["last_post_date"] = datetime.now(TIMEZONE).isoformat()
    save_state(state)
    return choice, state["posted_count"]


def rotation_snapshot():
    state = load_state()
    static = load_static_concepts()
    generated = load_generated()
    library = combined_concepts()
    unused = unused_concepts(library, state)
    key_set = bool(os.environ.get("GROQ_API_KEY"))
    last = "not run yet"
    if state.get("last_growth_attempt_date"):
        status = state.get("last_growth_status") or "unknown"
        added = state.get("last_growth_added", 0)
        err = state.get("last_growth_error") or ""
        last = f"{status} on {state['last_growth_attempt_date']}, added {added}"
        if err:
            last += f" ({err[:140]})"
    return {
        "static": len(static),
        "generated": len(generated),
        "total": len(library),
        "used": len(library) - len(unused),
        "unused": len(unused),
        "posted_count": int(state.get("posted_count") or 0),
        "recycle_count": int(state.get("recycle_count") or 0),
        "growth_label": "on" if key_set else "off (GROQ_API_KEY not set)",
        "last_growth": last,
        "mentorship_unused": sum(1 for concept in unused if concept.get("category") == MENTORSHIP_CATEGORY),
    }


def build_embed(concept, posted_count, now=None):
    now = now or datetime.now(TIMEZONE)
    fields = [
        {"name": "📖 Definition", "value": concept["definition"], "inline": False},
        {"name": "⚙️ How To Use It", "value": concept["how_to_use"], "inline": False},
        {"name": "🖥️ NQ Application", "value": concept["nq_tip"], "inline": False},
        {"name": "⏱️ Best Timeframes", "value": concept["timeframes"], "inline": True},
        {"name": "📅 Posted", "value": now.strftime("%A, %B %d %Y"), "inline": True},
    ]
    if concept.get("source"):
        fields.append({"name": "🎥 Source", "value": concept["source"], "inline": False})
    return {
        "title": concept["title"],
        "description": f"**{concept['category']}  ·  {concept['type']}**",
        "color": int(concept["color"]),
        "fields": fields,
        "footer": {"text": footer_text(posted_count)},
    }


def redact(text):
    secret = os.environ.get("GROQ_API_KEY") or ""
    cleaned = str(text)
    if secret:
        cleaned = cleaned.replace(secret, "[redacted]")
    return cleaned


def parse_concept_payload(content):
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text[: text.rfind("```")]
        text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(text[start : end + 1])
    if isinstance(data, dict):
        concepts = data.get("concepts")
        if isinstance(concepts, list):
            return concepts
        raise ValueError("JSON object had no concepts list")
    if isinstance(data, list):
        return data
    raise ValueError("unexpected Groq JSON")


def _growth_messages(existing, want):
    banned = "\n".join(f"- {concept.get('title', '')}" for concept in existing)
    system = (
        "You write short ICT (Inner Circle Trader) study cards for Smokey, a funded NQ futures trader. "
        "Voice: plain, direct, second person, New York time. No hype, no win rates, no guarantees. "
        "Every idea must be real ICT: liquidity, PD arrays, time of day, gaps, or profiles. "
        "No RSI, MACD, retail chart patterns, or Elliott Wave. Do not invent episode numbers. "
        f"Never use the category {MENTORSHIP_CATEGORY!r}. "
        "Source is a short label such as 'ICT Core Concepts' or 'ICT Quarterly Theory'. "
        f"Return JSON {{\"concepts\": [ ... exactly {want} objects ... ]}} with keys "
        "title, category, definition, how_to_use, nq_tip, timeframes, type, source. "
        "title starts with one emoji and stays under 60 characters. "
        "definition, how_to_use, and nq_tip are each under 280 characters. "
        "timeframes under 40, type under 32, category under 32, source under 80. "
        "nq_tip must mention NQ. Do not repeat or lightly rephrase a banned title."
    )
    user = f"Write {want} new concepts.\n\nBanned titles:\n{banned}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


async def groq_fetch(payload):
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set")
    timeout = aiohttp.ClientTimeout(total=120)
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(GROQ_URL, headers=headers, json=payload) as resp:
            return resp.status, await resp.text()


async def request_concepts(existing, want, fetch=None):
    fetch = fetch or groq_fetch
    messages = _growth_messages(existing, want)
    formats = (
        {
            "type": "json_schema",
            "json_schema": {"name": "ict_concepts", "strict": True, "schema": CONCEPT_SCHEMA},
        },
        {"type": "json_object"},
    )
    errors = []
    for response_format in formats:
        payload = {
            "model": GROQ_MODEL,
            "messages": messages,
            "temperature": 0.5,
            "max_tokens": 8192,
            "response_format": response_format,
        }
        status, body = await fetch(payload)
        if status == 200:
            try:
                message = json.loads(body)["choices"][0]["message"]
            except (KeyError, IndexError, json.JSONDecodeError, TypeError) as exc:
                errors.append(f"unreadable success body: {exc}")
                continue
            content = message.get("content") or ""
            if not content and isinstance(message.get("parsed"), (dict, list)):
                parsed = message["parsed"]
                if isinstance(parsed, dict) and isinstance(parsed.get("concepts"), list):
                    return parsed["concepts"]
                if isinstance(parsed, list):
                    return parsed
            try:
                return parse_concept_payload(content)
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                errors.append(f"unreadable concept JSON: {exc}")
                continue
        errors.append(f"{status}: {body[:300]}")
        if status not in (400, 422):
            break
    raise RuntimeError("Groq request failed: " + " | ".join(errors))


async def generate_batch(library, fetch=None):
    existing = list(library)
    accepted_all = []
    rejected_all = []
    for attempt in range(2):
        need = GROW_BATCH - len(accepted_all)
        if need <= 0:
            break
        try:
            raw = await request_concepts(existing, need, fetch=fetch)
        except Exception:
            if accepted_all:
                break
            raise
        if not raw:
            if not accepted_all:
                raise RuntimeError("Groq returned no concepts")
            break
        state = load_state()
        seq = next_gen_sequence(state, load_generated())
        accepted, rejected, seq = prepare_generated(raw, existing, seq)
        rejected_all.extend(rejected)
        if not accepted:
            if attempt == 0:
                continue
            break
        save_generated(load_generated() + accepted)
        state = load_state()
        state["next_gen_seq"] = seq
        save_state(state)
        existing.extend(accepted)
        accepted_all.extend(accepted)
    if not accepted_all:
        detail = "; ".join(rejected_all[:5]) or "no concepts passed validation"
        raise RuntimeError(detail)
    return accepted_all, rejected_all


async def ensure_library_depth(reason="daily", force=False, fetch=None):
    """Grow the library when fewer than 10 concepts are unused.

    A daily check retries a failed batch the next day. Pre-post and !ictgrow
    can try again the same day. Missing GROQ_API_KEY skips growth and does not
    raise, so scheduled posts keep working.
    """
    async with _grow_lock():
        if not os.environ.get("GROQ_API_KEY"):
            return {"status": "skipped", "reason": "no_key", "added": 0}
        state = load_state()
        library = combined_concepts()
        unused = len(unused_concepts(library, state))
        if not force and unused >= UNUSED_GROW_THRESHOLD:
            return {"status": "skipped", "reason": "enough_unused", "unused": unused, "added": 0}
        today = datetime.now(TIMEZONE).date().isoformat()
        if (
            not force
            and reason == "daily"
            and state.get("last_growth_attempt_date") == today
        ):
            return {
                "status": "skipped",
                "reason": "already_attempted_today",
                "unused": unused,
                "added": 0,
            }
        state["last_growth_attempt_date"] = today
        state["last_growth_status"] = "started"
        save_state(state)
        try:
            added, rejected = await generate_batch(library, fetch=fetch)
        except Exception as exc:
            message = redact(exc)
            print(f"[!] ICT concept generation failed ({reason}): {message}")
            if unused == 0:
                print(
                    "[!] No unused ICT concepts remain after the failed generation. "
                    "The next post will recycle only as a last resort so the channel does not go silent."
                )
            state = load_state()
            state["last_growth_status"] = "failed"
            state["last_growth_error"] = message[:300]
            state["last_growth_added"] = 0
            save_state(state)
            return {"status": "failed", "error": message, "added": 0, "unused": unused, "rejected": 0}
        state = load_state()
        state["last_growth_added"] = len(added)
        state["last_growth_rejected"] = len(rejected)
        state["last_growth_error"] = ""
        state["last_growth_status"] = "ok"
        save_state(state)
        print(f"[✓] Stored {len(added)} generated ICT concepts ({reason}). Rejected {len(rejected)}.")
        return {
            "status": "ok",
            "added": len(added),
            "rejected": len(rejected),
            "unused": unused,
        }


# ── Discord Webhook Post ───────────────────────────────────────────────────────
async def post_ict_concept():
    await ensure_library_depth(reason="pre-post")
    concept, posted_count = take_next_concept()
    webhook = os.environ.get("STRATEGY_WEBHOOK_URL")
    if not webhook:
        print("[!] STRATEGY_WEBHOOK_URL is not set. Concept was reserved but not posted.")
        return
    payload = {
        "username": "Smokey EDU",
        "avatar_url": "https://i.imgur.com/1TepzcE.jpeg",
        "content": "📚 **ICT Concept of the Week** — Study this, apply it, master it.",
        "embeds": [build_embed(concept, posted_count)],
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(webhook, json=payload) as resp:
            if resp.status in (200, 204):
                print(f"[✓] Posted: {concept['title']} (Concept {posted_count})")
            else:
                print(f"[✗] Failed: {resp.status} - {await resp.text()}")


def startup_self_check():
    concepts = load_static_concepts()
    errors = validate_library(concepts)
    if errors:
        detail = "\n".join(errors[:20])
        raise SystemExit(f"[!] Concept library failed validation:\n{detail}")
    print(f"[✓] ICT library OK — {len(concepts)} static concepts")
    if not os.environ.get("GROQ_API_KEY"):
        print("[!] GROQ_API_KEY is not set. ICT auto-growth is off. Scheduled posts still run.")


# ── Discord Bot (admin commands) ───────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    print(f"[✓] SmokeSignals bot online as {bot.user}")


@bot.command(name="testict")
@commands.has_permissions(administrator=True)
async def test_ict(ctx):
    await ctx.send("🔄 Firing ICT concept to #strategy...")
    await post_ict_concept()
    await ctx.send("✅ Done! Check #strategy.")


@bot.command(name="resetict")
@commands.has_permissions(administrator=True)
async def reset_ict(ctx):
    state = load_state()
    fresh = {
        "used_ids": [],
        "used_indices": [],
        "posted_count": 0,
        "last_post_date": None,
        "indices_migrated": True,
        "next_gen_seq": state.get("next_gen_seq", 1),
        "recycle_count": 0,
    }
    save_state(fresh)
    total = len(combined_concepts())
    await ctx.send(
        f"✅ ICT rotation reset. {total} concepts are unused again. Generated concepts were kept."
    )


@bot.command(name="ictstatus")
@commands.has_permissions(administrator=True)
async def ict_status(ctx):
    snap = rotation_snapshot()
    lines = [
        "**ICT library**",
        f"Static: {snap['static']}",
        f"Generated: {snap['generated']}",
        f"Total: {snap['total']}",
        f"Used: {snap['used']}",
        f"Unused: {snap['unused']}",
        f"Mentorship still unused: {snap['mentorship_unused']}",
        f"Posted (running count): {snap['posted_count']}",
        f"Times recycled: {snap['recycle_count']}",
        f"Auto-growth: {snap['growth_label']}",
        f"Last growth: {snap['last_growth']}",
    ]
    await ctx.send("\n".join(lines))


@bot.command(name="ictgrow")
@commands.has_permissions(administrator=True)
async def ict_grow(ctx):
    if not os.environ.get("GROQ_API_KEY"):
        await ctx.send("GROQ_API_KEY is not set on this service, so auto-growth is off. Nothing else was changed.")
        return
    await ctx.send("Generating a batch of ICT concepts…")
    result = await ensure_library_depth(reason="command", force=True)
    if result.get("status") == "ok":
        snap = rotation_snapshot()
        await ctx.send(
            f"✅ Added {result['added']}. Rejected {result.get('rejected', 0)}. "
            f"Unused now: {snap['unused']}. Generated total: {snap['generated']}."
        )
        return
    err = result.get("error") or result.get("reason") or "unknown error"
    await ctx.send(f"Generation failed: {err[:500]}")


# ── Scheduler ─────────────────────────────────────────────────────────────────
async def scheduler():
    await bot.wait_until_ready()
    print("[*] Scheduler running — Mon & Thu 6:00 PM ET")
    while not bot.is_closed():
        now = datetime.now(TIMEZONE)
        if now.weekday() in POST_DAYS and now.hour == POST_TIME.hour and now.minute == POST_TIME.minute:
            state = load_state()
            last = state.get("last_post_date")
            if last:
                last_dt = datetime.fromisoformat(last)
                if (now - last_dt).total_seconds() < 60:
                    await asyncio.sleep(30)
                    continue
            await post_ict_concept()
        await asyncio.sleep(30)


async def growth_loop():
    await bot.wait_until_ready()
    print("[*] ICT auto-growth check running (daily while unused concepts are under 10)")
    while not bot.is_closed():
        try:
            await ensure_library_depth(reason="daily")
        except Exception as exc:
            print(f"[!] ICT auto-growth check crashed: {redact(exc)}")
        await asyncio.sleep(3600)


async def main():
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise SystemExit("[!] DISCORD_TOKEN is not set. Refusing to start.")
    if not os.environ.get("REDIS_URL"):
        raise SystemExit("[!] REDIS_URL is not set. Refusing to start.")
    if not os.environ.get("STRATEGY_WEBHOOK_URL"):
        raise SystemExit("[!] STRATEGY_WEBHOOK_URL is not set. Refusing to start.")
    get_redis().ping()
    startup_self_check()
    async with bot:
        bot.loop.create_task(scheduler())
        bot.loop.create_task(growth_loop())
        await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())
