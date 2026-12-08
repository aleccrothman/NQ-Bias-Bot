"""
Ask SmokeyNQ — Discord side
===========================

Adds the AI trading coach to the Smokey Bias Bot, as both `!ask` and `/ask`.
It does NOT have its own AI. It calls the same coach that runs on smokeynq.com
(POST /api/ask), so the website and Discord share one brain, one system prompt,
one ICT knowledge base and one daily budget.

The website recognises the bot by the X-Bot-Secret header and gives each Discord
user their own daily limit (instead of one shared IP limit) plus follow-up memory.

Railway variables (on THIS bot service):
  AI_COACH_BOT_SECRET   required. Must be the exact same value as
                        AI_COACH_BOT_SECRET on the smokey-command-center service.
  SITE_ASK_URL          optional. Default https://smokeynq.com/api/ask
  ASK_CHANNEL_IDS       optional. Comma-separated channel IDs where !ask / /ask
                        work. Empty = works in every channel.
  DISCORD_GUILD_ID      optional. Your server ID. Makes /ask show up instantly
                        instead of taking up to an hour the first time.
  BOT_ADMIN_IDS         optional. Comma-separated Discord user IDs allowed to run
                        the admin commands (!testbias, !post, ...). Server admins
                        are always allowed.

Commands:
  !ask <question>   or   /ask question:<...>   -> answer from the coach
  !newchat                                     -> forget your follow-up history

Everything else on the bot (test triggers, tweet drafting) is locked to admins
here, because members will now be talking to this bot.
"""

import os
import time
import asyncio
import requests

_version = "ask-command-v1"

SITE_ASK_URL = os.getenv("SITE_ASK_URL", "https://smokeynq.com/api/ask").strip()
BOT_SECRET = os.getenv("AI_COACH_BOT_SECRET", "").strip()
GUILD_ID = os.getenv("DISCORD_GUILD_ID", "").strip()


def _id_set(name):
    return {x.strip() for x in os.getenv(name, "").split(",") if x.strip()}


ASK_CHANNEL_IDS = _id_set("ASK_CHANNEL_IDS")
BOT_ADMIN_IDS = _id_set("BOT_ADMIN_IDS")

# Commands anyone in the server may use. Everything else is admin-only.
PUBLIC_COMMANDS = {"ask", "newchat"}

MAX_QUESTION_CHARS = 2000      # the site's limit for the bot
HISTORY_TURNS = 8              # exchanges remembered per user
HISTORY_IDLE_SECONDS = 30 * 60 # forget a conversation after 30 min of silence
FOOTER = "\n-# Education only, not financial advice. `!newchat` to start fresh."

# user_id -> {"turns": [{"role", "content"}...], "last": unix_time}
_history = {}


# ── History ─────────────────────────────────────────────────────────────────

def _get_history(user_id):
    h = _history.get(user_id)
    if not h:
        return []
    if time.time() - h["last"] > HISTORY_IDLE_SECONDS:
        _history.pop(user_id, None)
        return []
    return list(h["turns"])


def _remember(user_id, question, answer):
    turns = _get_history(user_id)
    turns += [{"role": "user", "content": question},
              {"role": "assistant", "content": answer}]
    _history[user_id] = {"turns": turns[-HISTORY_TURNS * 2:], "last": time.time()}


# ── Call the website coach ──────────────────────────────────────────────────

def ask_site(question, user_id):
    """Blocking call to smokeynq.com/api/ask. Returns (ok, text). Never raises."""
    if not BOT_SECRET:
        return False, ("Ask isn't switched on yet: `AI_COACH_BOT_SECRET` isn't set on the bot. "
                       "Ping Smokey.")
    try:
        resp = requests.post(
            SITE_ASK_URL,
            json={"question": question, "user": str(user_id),
                  "history": _get_history(user_id)},
            headers={"X-Bot-Secret": BOT_SECRET},
            timeout=40,
        )
        try:
            data = resp.json()
        except Exception:
            print("[ASK] Non-JSON response " + str(resp.status_code) + ": " + resp.text[:200])
            return False, "The coach is having a moment. Try again in a minute."
        if data.get("ok") and data.get("answer"):
            _remember(user_id, question, data["answer"])
            return True, data["answer"]
        return False, data.get("error") or "The coach is having a moment. Try again in a minute."
    except requests.Timeout:
        return False, "The coach took too long to answer. Try again in a minute."
    except Exception as e:
        print("[ASK] Request failed: " + str(e))
        return False, "Couldn't reach the coach right now. Try again in a minute."


def _chunks(text, size=1900):
    """Split on line breaks where possible so Discord messages stay under 2000 chars."""
    out = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        if cut < size // 2:
            cut = size
        out.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        out.append(text)
    return out


def _channel_allowed(channel_id):
    return not ASK_CHANNEL_IDS or str(channel_id) in ASK_CHANNEL_IDS


def _channel_hint():
    return " ".join("<#" + c + ">" for c in sorted(ASK_CHANNEL_IDS))


def _is_admin(user):
    if str(getattr(user, "id", "")) in BOT_ADMIN_IDS:
        return True
    perms = getattr(user, "guild_permissions", None)   # None in DMs
    return bool(perms and perms.administrator)


# ── Registration ────────────────────────────────────────────────────────────

def register_ask_command(bot):
    """Call once inside run_bot(), after register_tweet_commands(bot)."""
    import discord
    from discord import app_commands

    # Lock every non-public command to admins. Silent for everyone else.
    async def _admin_gate(ctx):
        if ctx.command and ctx.command.name in PUBLIC_COMMANDS:
            return True
        return _is_admin(ctx.author)

    bot.add_check(_admin_gate)

    async def _on_command_error(ctx, error):
        from discord.ext import commands as _c
        if isinstance(error, (_c.CheckFailure, _c.CommandNotFound)):
            return  # non-admin poking at admin commands, or a typo: stay quiet
        print("[COMMANDS] Error in " + str(ctx.command) + ": " + str(error))

    bot.add_listener(_on_command_error, "on_command_error")

    async def _answer(question, user_id):
        loop = asyncio.get_event_loop()
        ok, text = await loop.run_in_executor(None, ask_site, question, user_id)
        return _chunks(text + FOOTER) if ok else ["⚠️ " + text]

    # ── !ask ────────────────────────────────────────────────────────────────
    @bot.command(name="ask")
    async def askcmd(ctx, *, question: str = None):
        if not _channel_allowed(ctx.channel.id):
            await ctx.reply("Ask me in " + _channel_hint() + " 👍", mention_author=False)
            return
        question = (question or "").strip()
        if len(question) < 3:
            await ctx.reply(
                "Ask me anything about trading. Examples:\n"
                "`!ask what's an iFVG and how does Smokey use it?`\n"
                "`!ask how do trailing drawdowns work on prop firms?`\n"
                "`!ask why does price sweep the Asia low?`",
                mention_author=False)
            return
        if len(question) > MAX_QUESTION_CHARS:
            await ctx.reply("Keep it under " + str(MAX_QUESTION_CHARS) + " characters.",
                            mention_author=False)
            return
        async with ctx.typing():
            parts = await _answer(question, ctx.author.id)
        await ctx.reply(parts[0], mention_author=False)
        for p in parts[1:]:
            await ctx.send(p)

    # ── !newchat ────────────────────────────────────────────────────────────
    @bot.command(name="newchat")
    async def newchatcmd(ctx):
        _history.pop(ctx.author.id, None)
        await ctx.reply("Fresh start. Ask away with `!ask`.", mention_author=False)

    # ── /ask (slash command) ────────────────────────────────────────────────
    @bot.tree.command(name="ask", description="Ask the SmokeyNQ AI coach a trading question")
    @app_commands.describe(question="Your trading question")
    async def ask_slash(interaction: discord.Interaction, question: app_commands.Range[str, 3, 2000]):
        if not _channel_allowed(interaction.channel_id):
            await interaction.response.send_message(
                "Ask me in " + _channel_hint() + " 👍", ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        parts = await _answer(question.strip(), interaction.user.id)
        header = "**Q:** " + (question if len(question) <= 300 else question[:297] + "...") + "\n\n"
        first = header + parts[0]
        if len(first) > 2000:
            await interaction.followup.send(header.strip())
        else:
            parts[0] = first
        for p in parts:
            await interaction.followup.send(p)

    # Sync /ask once the bot is online. add_listener does not replace the main
    # file's on_ready, it runs alongside it.
    synced = {"done": False}

    async def _sync_tree():
        if synced["done"]:
            return
        synced["done"] = True
        try:
            if GUILD_ID:
                guild = discord.Object(id=int(GUILD_ID))
                bot.tree.copy_global_to(guild=guild)
                cmds = await bot.tree.sync(guild=guild)
                print("[ASK] Synced " + str(len(cmds)) + " slash command(s) to guild " + GUILD_ID)
            else:
                cmds = await bot.tree.sync()
                print("[ASK] Synced " + str(len(cmds)) + " global slash command(s) "
                      "(can take up to an hour to appear; set DISCORD_GUILD_ID for instant)")
        except Exception as e:
            print("[ASK] Slash command sync failed: " + str(e))

    bot.add_listener(_sync_tree, "on_ready")

    print("[ASK] " + _version + " registered (!ask, !newchat, /ask) -> " + SITE_ASK_URL
          + (" | secret set" if BOT_SECRET else " | AI_COACH_BOT_SECRET NOT SET"))
