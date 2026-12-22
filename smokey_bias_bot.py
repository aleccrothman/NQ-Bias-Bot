"""
Smokey Bias Bot - Final
Schedule (New York time, daylight saving handled automatically):
  07:00 ET - Macro news from Forex Factory
  08:00 ET - Morning bias + chart screenshot
  09:00 ET - NYO update + chart screenshot
  17:00 ET - EOD score + win rate\n"""

import os
from tweet_prompts import register_tweet_commands
# Ask SmokeyNQ (!ask / /ask). Safe import: if the file is missing, the bot still runs.
try:
    from ask_command import register_ask_command
except Exception as _ask_e:
    print("[ASK] ask_command not available (" + str(_ask_e) + ") - !ask disabled")
    register_ask_command = None
import json
import time
import requests
import yfinance as yf
from datetime import datetime, timedelta
from pathlib import Path
from bs4 import BeautifulSoup
import pytz

# ── Vision verification (Opus 4.7 cross-check of bias call) ──
# Safe import: if the module or its deps are missing, vision is simply skipped.
try:
    from bias_vision import (
        verify_bias, apply_vision_adjustment,
        verify_nyo_bias, format_nyo_vision_note,
    )
    VISION_AVAILABLE = True
except ImportError as _e:
    print("[VISION] bias_vision module not available (" + str(_e) + ") — vision checks disabled")
    VISION_AVAILABLE = False
    def verify_bias(**kwargs):
        return None
    def apply_vision_adjustment(original_bias, original_grade, verification):
        return original_bias, original_grade, None
    def verify_nyo_bias(**kwargs):
        return None
    def format_nyo_vision_note(verification):
        return None

# CONFIG
TELEGRAM_BOT_TOKEN  = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID    = os.getenv("TELEGRAM_CHAT_ID", "")
TELEGRAM_CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "-1003726448503")

# ── Telegram disabled (broadcast to Discord only). Flip to True to restore. ──
TELEGRAM_ENABLED = os.getenv("TELEGRAM_ENABLED", "false").lower() == "true"

TV_USERNAME  = os.getenv("TV_USERNAME", "")
TV_PASSWORD  = os.getenv("TV_PASSWORD", "")
TV_CHART_URL = "https://www.tradingview.com/chart/hcbriKzA/"  # Your saved 15m NQ chart

DISCORD_WEBHOOK_NEWS  = os.getenv("DISCORD_WEBHOOK_NEWS",  "")
DISCORD_WEBHOOK_BIAS  = os.getenv("DISCORD_WEBHOOK_BIAS",  "")
DISCORD_WEBHOOK_NYO   = os.getenv("DISCORD_WEBHOOK_NYO",   "")
DISCORD_WEBHOOK_EOD   = os.getenv("DISCORD_WEBHOOK_EOD",   "")
DISCORD_WEBHOOK_XDRAFTS = os.getenv("DISCORD_WEBHOOK_XDRAFTS", "")

# ── Auto X-drafts paused (manual !post/!thread still work). Flip to True to restore. ──
XDRAFTS_ENABLED = os.getenv("XDRAFTS_ENABLED", "false").lower() == "true"
DISCORD_WEBHOOK_ERRORS = os.getenv("DISCORD_WEBHOOK_ERRORS", "")

# ── Verse of the Day ──────────────────────────────────────────────────────────
DISCORD_WEBHOOK_ANNOUNCEMENTS = os.getenv("DISCORD_WEBHOOK_ANNOUNCEMENTS", "")

VERSE_POOL = [
    ("Philippians 4:13",  "I can do all things through Christ who strengthens me."),
    ("Proverbs 3:5-6",    "Trust in the Lord with all your heart and lean not on your own understanding; in all your ways submit to him, and he will make your paths straight."),
    ("Joshua 1:9",        "Be strong and courageous. Do not be afraid; do not be discouraged, for the Lord your God will be with you wherever you go."),
    ("Jeremiah 29:11",    "For I know the plans I have for you, declares the Lord, plans to prosper you and not to harm you, plans to give you hope and a future."),
    ("Romans 8:28",       "And we know that in all things God works for the good of those who love him, who have been called according to his purpose."),
    ("Isaiah 40:31",      "But those who hope in the Lord will renew their strength. They will soar on wings like eagles; they will run and not grow weary, they will walk and not be faint."),
    ("Psalm 46:1",        "God is our refuge and strength, an ever-present help in trouble."),
    ("Proverbs 16:3",     "Commit to the Lord whatever you do, and he will establish your plans."),
    ("Matthew 6:33",      "But seek first his kingdom and his righteousness, and all these things will be given to you as well."),
    ("2 Timothy 1:7",     "For the Spirit God gave us does not make us timid, but gives us power, love and self-discipline."),
    ("Psalm 23:1",        "The Lord is my shepherd, I lack nothing."),
    ("Romans 5:3-4",      "We also glory in our sufferings, because we know that suffering produces perseverance; perseverance, character; and character, hope."),
    ("Proverbs 4:7",      "The beginning of wisdom is this: Get wisdom. Though it cost all you have, get understanding."),
    ("Psalm 37:4",        "Take delight in the Lord, and he will give you the desires of your heart."),
    ("Matthew 5:6",       "Blessed are those who hunger and thirst for righteousness, for they will be filled."),
    ("1 Corinthians 10:31", "So whether you eat or drink or whatever you do, do it all for the glory of God."),
    ("Colossians 3:23",   "Whatever you do, work at it with all your heart, as working for the Lord, not for human masters."),
    ("Proverbs 13:11",    "Dishonest money dwindles away, but whoever gathers money little by little makes it grow."),
    ("Luke 12:15",        "Watch out! Be on your guard against all kinds of greed; life does not consist in an abundance of possessions."),
    ("James 1:5",         "If any of you lacks wisdom, you should ask God, who gives generously to all without finding fault, and it will be given to you."),
    ("Psalm 119:105",     "Your word is a lamp for my feet, a light on my path."),
    ("Proverbs 11:14",    "For lack of guidance a nation falls, but victory is won through many advisers."),
    ("Romans 12:2",       "Do not conform to the pattern of this world, but be transformed by the renewing of your mind."),
    ("Galatians 6:9",     "Let us not become weary in doing good, for at the proper time we will reap a harvest if we do not give up."),
    ("Psalm 90:12",       "Teach us to number our days, that we may gain a heart of wisdom."),
    ("Proverbs 27:1",     "Do not boast about tomorrow, for you do not know what a day may bring."),
    ("Matthew 11:28",     "Come to me, all you who are weary and burdened, and I will give you rest."),
    ("1 Peter 5:7",       "Cast all your anxiety on him because he cares for you."),
    ("Psalm 27:1",        "The Lord is my light and my salvation — whom shall I fear? The Lord is the stronghold of my life — of whom shall I be afraid?"),
    ("Proverbs 22:1",     "A good name is more desirable than great riches; to be esteemed is better than silver or gold."),
]

def get_verse_of_the_day():
    """Fetch verse from bible-api.com with fallback to curated pool."""
    # Use day of year to pick a consistent verse from the pool each day
    day_of_year = datetime.now(ET).timetuple().tm_yday
    fallback = VERSE_POOL[day_of_year % len(VERSE_POOL)]

    try:
        # Pick a reference from pool and fetch full text from API
        ref, _ = fallback
        encoded = ref.replace(" ", "%20").replace(":", "%3A").replace("-", "-")
        resp = requests.get(
            f"https://bible-api.com/{encoded}",
            timeout=8
        )
        if resp.ok:
            data = resp.json()
            text = data.get("text", "").strip().replace("\n", " ")
            reference = data.get("reference", ref)
            if text:
                return reference, text
    except Exception as e:
        print(f"  -> Bible API failed: {e}")

    return fallback

def run_verse_of_the_day():
    """Post daily Bible verse to #announcements on Discord and Telegram."""
    if job_already_ran("votd"):
        print("  -> Verse of the day already ran today, skipping")
        return
    mark_job_ran("votd")
    print("\n[" + datetime.now(ET).strftime("%Y-%m-%d %H:%M ET") + "] Running verse of the day...")
    try:
        reference, text = get_verse_of_the_day()
        date_str = datetime.now(ET).strftime("%A, %B %d")

        # ── Discord embed → #announcements (disabled - verse now in daily bias embed) ──
        if False and DISCORD_WEBHOOK_ANNOUNCEMENTS:
            embed = {
                "title": "✝️  Verse of the Day",
                "description": f"*\"{text}\"*",
                "color": 0x2C3E6B,
                "fields": [
                    {"name": "📖  Reference", "value": f"**{reference}**", "inline": True},
                    {"name": "📅  Date", "value": date_str, "inline": True},
                ],
                "footer": {"text": "SmokeyNQ  •  Have a blessed trading day."},
                "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            payload = {
                "username": "SmokeyNQ",
                "avatar_url": "https://i.imgur.com/8yGNdYt.jpeg",
                "embeds": [embed],
            }
            resp = requests.post(DISCORD_WEBHOOK_ANNOUNCEMENTS, json=payload, timeout=10)
            if resp.ok:
                print(f"  -> Verse posted to #announcements: {reference}")
            else:
                print(f"  -> Discord failed: {resp.status_code}")

        # ── Telegram ─────────────────────────────────────────────────────────
        tg_msg = (
            f"✝️ <b>Verse of the Day | {date_str}</b>\n"
            f"--------------------\n"
            f"<i>\"{text}\"</i>\n"
            f"--------------------\n"
            f"<b>{reference}</b>\n"
            f"<i>Have a blessed trading day. 🙏</i>"
        )
        send_telegram_text(tg_msg)

    except Exception as e:
        print(f"  -> Verse of the day error: {e}")



# Optional: if set, bot listens for !test* commands in Discord
DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")

# Optional: if set, enables !reply command
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# ── Bot Avatar URLs ───────────────────────────────────────────────────────────
AVATAR_NEWS = "https://i.imgur.com/SfAZTze.jpeg"
AVATAR_BIAS = "https://i.imgur.com/8yGNdYt.jpeg"
AVATAR_NYO  = "https://i.imgur.com/C66iZ8S.jpeg"
AVATAR_EOD  = "https://i.imgur.com/fjvo4SM.jpeg"

SYMBOL          = "NQ=F"
IFVG_RANGE_PTS  = 100
IFVG_LOOKBACK_H = 48

def fmt(val, decimals=2):
    """Safely format a number, returning N/A if None."""
    if val is None:
        return "N/A"
    try:
        return str(round(float(val), decimals))
    except Exception:
        return "N/A"

ET  = pytz.timezone("America/New_York")
UTC = pytz.utc

SCREENSHOT_PATH = Path("/tmp/nq_chart.png")
WINRATE_FILE      = Path("/data/nq_winrate.json")
TODAY_STATE_FILE  = Path("/data/today_state.json")
LEVELS_FILE     = Path("/data/tv_levels.json")
JOBS_RAN_FILE   = Path("/data/jobs_ran.json")

# ── US BANK HOLIDAYS (NQ futures closed) ─────────────────────────────────────
US_HOLIDAYS_2026 = {
    "2026-01-01",  # New Year's Day
    "2026-01-19",  # MLK Day
    "2026-02-16",  # Presidents Day
    "2026-04-03",  # Good Friday
    "2026-05-25",  # Memorial Day
    "2026-07-03",  # Independence Day (observed)
    "2026-09-07",  # Labor Day
    "2026-11-26",  # Thanksgiving
    "2026-11-27",  # Black Friday (early close, skip)
    "2026-12-25",  # Christmas
}

US_HOLIDAYS_2027 = {
    "2027-01-01",  # New Year's Day
    "2027-01-18",  # MLK Day
    "2027-02-15",  # Presidents Day
    "2027-03-26",  # Good Friday
    "2027-05-31",  # Memorial Day
    "2027-07-05",  # Independence Day (observed)
    "2027-09-06",  # Labor Day
    "2027-11-25",  # Thanksgiving
    "2027-12-24",  # Christmas (observed)
}

US_HOLIDAYS = US_HOLIDAYS_2026 | US_HOLIDAYS_2027

def is_market_holiday():
    """Return True if today is a US bank/market holiday."""
    today = datetime.now(ET).strftime("%Y-%m-%d")
    if today in US_HOLIDAYS:
        print("[HOLIDAY] " + today + " is a market holiday - skipping all jobs")
        return True
    return False




def load_jobs_ran():
    """Load today's jobs-ran state - stored inside winrate file for persistence."""
    try:
        data = load_winrate()
        today = datetime.now(ET).strftime("%Y-%m-%d")
        jobs = data.get("jobs_ran", {})
        if jobs.get("date") == today:
            return jobs.get("ran", {})
        return {}
    except Exception:
        return {}

# In-memory copy of jobs done today, so a disk problem can never cause repeat posts
_RAN_TODAY = set()
_LAST_TRY  = {}
_FAILED    = {}

# Jobs that retry when they fail or were missed: job -> (due, stop retrying), ET minutes.
# The morning call stops before the 9:30 open so a bias is never posted in hindsight.
RETRY_WINDOWS = {
    "morning": (8 * 60,  9 * 60 + 25),
    "nyo":     (9 * 60,  9 * 60 + 45),
    "eod":     (17 * 60, 18 * 60),
}
RETRY_EVERY_SEC = 300


def _day_key(job_name):
    return job_name + "_" + datetime.now(ET).strftime("%Y-%m-%d")


def job_failed(job_name, reason):
    """A job could not finish. Alerts Discord on the first failure of the day only."""
    key = _day_key(job_name)
    print("  -> " + job_name + " failed: " + str(reason))
    if key in _FAILED:
        return
    _FAILED[key] = "failing"
    note = "Nothing was posted."
    window = RETRY_WINDOWS.get(job_name)
    now = datetime.now(ET)
    if window and window[0] <= now.hour * 60 + now.minute < window[1]:
        note += " Retrying every 5 minutes until " + str((window[1] // 60 - 1) % 12 + 1) + ":" + str(window[1] % 60).zfill(2) + (" AM" if window[1] < 720 else " PM") + " ET."
    send_error_alert(job_name.upper() + " job failed", str(reason) + "\n" + note)


def has_bias_for_today():
    """True only if the stored bias was called today (never yesterday's)."""
    return bool(today_state.get("bias")) and today_state.get("date") == datetime.now(ET).strftime("%Y-%m-%d")


def retry_unfinished_jobs(now_et, runners):
    """Re-run any due job that has not finished today. Called by the scheduler loop."""
    mins = now_et.hour * 60 + now_et.minute
    for job_name, (due, stop) in RETRY_WINDOWS.items():
        key = _day_key(job_name)
        if mins <= due or job_already_ran(job_name):
            continue
        if mins >= stop:
            if _FAILED.get(key) == "failing":
                _FAILED[key] = "gave up"
                send_error_alert(job_name.upper() + " job gave up", "Still failing at the cutoff. No post went out today.")
            continue
        if time.time() - _LAST_TRY.get(key, 0) < RETRY_EVERY_SEC:
            continue
        print("[SCHEDULER] Retrying: " + job_name)
        runners[job_name]()


def mark_job_ran(job_name):
    """Record that a job has run today - persisted in winrate file."""
    _RAN_TODAY.add(_day_key(job_name))
    try:
        today = datetime.now(ET).strftime("%Y-%m-%d")
        ran = load_jobs_ran()
        ran[job_name] = datetime.now(ET).strftime("%H:%M ET")
        data = load_winrate()
        data["jobs_ran"] = {"date": today, "ran": ran}
        save_winrate(data)
        print("  -> Marked job ran: " + job_name)
    except Exception as e:
        print("  -> Failed to mark job ran: " + str(e))

def job_already_ran(job_name):
    """Return True if this job already ran today."""
    if _day_key(job_name) in _RAN_TODAY:
        return True
    ran = load_jobs_ran()
    return job_name in ran


def load_tv_levels():
    """Load TradingView levels sent via webhook. Returns today's levels or empty dict."""
    if not LEVELS_FILE.exists():
        return {}
    try:
        data = json.loads(LEVELS_FILE.read_text())
        today = datetime.now(ET).strftime("%Y-%m-%d")
        return data.get(today, {})
    except Exception:
        return {}

today_state = {
    "bias": None, "score": 0,
    "midnight_open": None,
    "asia_high": None, "asia_low": None,
    "london_high": None, "london_low": None,
    "pdh": None, "pdl": None, "date": None,
}


# WIN RATE TRACKER

def save_today_state():
    """Persist today_state to disk so it survives bot restarts."""
    try:
        TODAY_STATE_FILE.write_text(json.dumps(today_state))
    except Exception as e:
        print("  -> Failed to save today_state: " + str(e))


def load_today_state():
    """Load today_state from disk if it exists and is from today."""
    try:
        if not TODAY_STATE_FILE.exists():
            return
        data = json.loads(TODAY_STATE_FILE.read_text())
        today = datetime.now(ET).strftime("%Y-%m-%d")
        if data.get("date") == today:
            today_state.update(data)
            print("  -> Loaded today_state from disk: " + str(data.get("bias")) + " bias")
        else:
            print("  -> today_state on disk is from a different day, ignoring")
    except Exception as e:
        print("  -> Failed to load today_state: " + str(e))


def load_winrate():
    if WINRATE_FILE.exists():
        try:
            return json.loads(WINRATE_FILE.read_text())
        except Exception:
            pass
    return {"wins": 0, "losses": 0, "neutrals": 0, "history": []}

def save_winrate(data):
    WINRATE_FILE.write_text(json.dumps(data, indent=2))

def record_result(bias_direction, delivered):
    data = load_winrate()
    date_str = datetime.now(ET).strftime("%Y-%m-%d")
    if bias_direction == "neutral":
        data["neutrals"] += 1
        result = "N"
    elif delivered:
        data["wins"] += 1
        result = "W"
    else:
        data["losses"] += 1
        result = "L"
    data["history"].append({"date": date_str, "bias": bias_direction, "delivered": delivered, "result": result})
    data["history"] = data["history"][-30:]
    save_winrate(data)
    return data


def score_bias(bias_direction, price_diff):
    """EOD scoring. price_diff = close minus Midnight Open.
    win    = 100+ pts in the bias direction
    failed = more than 75 pts against the bias
    choppy = everything else, including 76-99 pts in the bias direction
    """
    if bias_direction not in ("bullish", "bearish"):
        return "choppy"
    move = price_diff if bias_direction == "bullish" else -price_diff
    if move >= 100:
        return "win"
    if move < -75:
        return "failed"
    return "choppy"


def chop_reason_text(bias_direction, price_diff):
    """Why a day was scored choppy, in words that match the real move."""
    if abs(price_diff) <= 75:
        return "Price stayed within 75pts of MO - no clear delivery"
    if bias_direction not in ("bullish", "bearish"):
        return "Neutral bias - no direction to score"
    return "Closed " + str(int(abs(price_diff))) + "pts in bias direction - short of the 100pt target"


def record_result_v2(bias_direction, result_type):
    """Enhanced scoring: win/failed/choppy/neutral."""
    data = load_winrate()
    date_str = datetime.now(ET).strftime("%Y-%m-%d")
    if result_type == "win":
        data["wins"] += 1
        result = "W"
    elif result_type == "failed":
        data["losses"] += 1
        result = "L"
    else:
        data["neutrals"] += 1
        result = "C"
    data["history"].append({"date": date_str, "bias": bias_direction, "result_type": result_type, "result": result})
    data["history"] = data["history"][-30:]
    save_winrate(data)
    return data


def build_eod_message_v2(bias_direction, result_type, current_price, midnight_open, price_diff, winrate_data):
    date_str = datetime.now(ET).strftime("%a %b %d")
    wins     = winrate_data["wins"]
    losses   = winrate_data["losses"]
    neutrals = winrate_data["neutrals"]
    total    = wins + losses
    streak   = "".join(r["result"] for r in winrate_data["history"][-10:])

    if result_type == "win":
        verdict     = "DELIVERED"
        result_icon = "✅"
    elif result_type == "failed":
        verdict     = "FAILED"
        result_icon = "❌"
    else:
        verdict     = "CHOPPY DAY"
        result_icon = "⚪"

    bias_icon     = "🟢" if bias_direction == "bullish" else "🔴" if bias_direction == "bearish" else "⚪"
    direction_str = "above" if price_diff > 0 else "below"
    diff_str      = str(round(abs(price_diff))) + "pts " + direction_str + " MO"

    # Choppy day analysis
    if result_type == "choppy":
        chop_reason = chop_reason_text(bias_direction, price_diff)
    elif result_type == "win":
        chop_reason = ""
    else:
        chop_reason = "Price moved against bias direction"

    msg  = "--------------------\n"
    msg += "📋 <b>EOD Score | " + date_str + "</b>\n"
    msg += "--------------------\n"
    msg += bias_icon + " Bias: <b>" + bias_direction.upper() + "</b>  -&gt;  " + result_icon + " <b>" + verdict + "</b>\n"
    msg += "Close: <b>" + fmt(current_price) + "</b>  (" + diff_str + ")\n"
    msg += "MO:    <b>" + fmt(midnight_open) + "</b>\n"
    if chop_reason:
        msg += "<i>" + chop_reason + "</i>\n"
    msg += "--------------------\n"
    msg += str(wins) + "W  " + str(losses) + "L  " + str(neutrals) + "C\n"
    if total >= 10:
        pct = round(wins / total * 100)
        msg += "<b>Win Rate: " + str(pct) + "%</b> (" + str(total) + " directional days)\n"
    else:
        remaining = 10 - total
        msg += "Streak so far: " + streak + "\n"
        msg += "<i>" + str(remaining) + " more days to unlock win rate %</i>\n"
    msg += "--------------------\n"
    msg += "<i>W=Win  C=Chop  L=Loss</i>\n"
    msg += "<i>Not financial advice.</i>"
    return msg

def get_winrate_summary():
    data = load_winrate()
    wins = data["wins"]
    losses = data["losses"]
    neutrals = data["neutrals"]
    total = wins + losses
    msg = "<b>Bias Win Rate</b>\n"
    msg += str(wins) + "W  " + str(losses) + "L  " + str(neutrals) + "C\n"
    if total >= 10:
        pct = round(wins / total * 100)
        msg += "<b>" + str(pct) + "% accuracy</b> (" + str(total) + " directional days)\n"
    else:
        remaining = 10 - total
        msg += "<i>Building sample size (" + str(remaining) + " more days needed)</i>\n"
    if data["history"] and len(data["history"]) >= 3:
        streak = "".join(r["result"] for r in data["history"][-10:])
        msg += "Last " + str(len(data["history"][-10:])) + ": " + streak + "\n"
    return msg


# FOREX FACTORY NEWS SCRAPER

def get_forex_factory_news(days=3):
    """Fetch today + next N days of high/medium impact USD news from Forex Factory XML feed.
    Times in XML are GMT - we convert to ET."""
    try:
        import xml.etree.ElementTree as ET_xml
        url = "https://nfs.faireconomy.media/ff_calendar_thisweek.xml"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()

        root = ET_xml.fromstring(resp.content)
        today_et = datetime.now(ET).date()
        cutoff = today_et + timedelta(days=days)
        all_events = {}

        for event in root.findall("event"):
            currency = event.findtext("country", "")
            if currency != "USD":
                continue

            impact = event.findtext("impact", "").lower()
            if impact not in ["high", "medium"]:
                continue

            impact_key = "red" if impact == "high" else "orange"
            title = event.findtext("title", "Unknown")
            date_str = event.findtext("date", "")
            time_str_raw = event.findtext("time", "") or ""
            forecast = event.findtext("forecast", "-") or "-"
            previous = event.findtext("previous", "-") or "-"

            # Parse date (format: MM-DD-YYYY)
            try:
                event_date = datetime.strptime(date_str, "%m-%d-%Y").date()
            except Exception:
                try:
                    event_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                except Exception:
                    continue

            if event_date < today_et or event_date > cutoff:
                continue

            # Convert GMT time to ET
            display_time = "All Day"
            during_kill_zone = False
            et_hour = -1
            if time_str_raw and time_str_raw.strip():
                try:
                    # XML times are like "8:30am" in GMT
                    t_clean = time_str_raw.strip().upper()
                    # Try parsing GMT time
                    for fmt in ["%I:%M%p", "%I:%M %p", "%H:%M"]:
                        try:
                            parsed_gmt = datetime.strptime(t_clean, fmt)
                            # Convert GMT to ET (ET = GMT - 4 during DST, GMT - 5 during standard)
                            now_utc = datetime.now(pytz.utc)
                            now_et_check = now_utc.astimezone(ET)
                            utc_offset = int(now_et_check.utcoffset().total_seconds() / 3600)  # e.g. -4
                            et_hour = (parsed_gmt.hour + utc_offset) % 24
                            et_min = parsed_gmt.minute
                            # Format as 12hr ET
                            et_dt = parsed_gmt.replace(hour=et_hour, minute=et_min)
                            display_time = et_dt.strftime("%-I:%M %p") + " ET"
                            # Kill zone check (today only): 7-10 AM ET
                            if event_date == today_et and 7 <= et_hour < 10:
                                during_kill_zone = True
                            break
                        except Exception:
                            continue
                except Exception:
                    display_time = time_str_raw

            date_key = event_date.strftime("%a %b %d")
            if date_key not in all_events:
                all_events[date_key] = []
            all_events[date_key].append({
                "time": display_time,
                "event": title,
                "impact": impact_key,
                "forecast": forecast,
                "previous": previous,
                "during_kill_zone": during_kill_zone,
                "date": event_date,
                "sort_hour": et_hour if display_time != "All Day" else -1,
            })

        # Sort each day by ET hour
        for date_key in all_events:
            all_events[date_key].sort(key=lambda x: x["sort_hour"])

        # Sort days chronologically
        sorted_events = dict(sorted(all_events.items(), key=lambda x: x[1][0]["date"] if x[1] else today_et))
        return sorted_events

    except Exception as e:
        print("Forex Factory XML fetch failed: " + str(e))
        return None  # None = could not load. {} = loaded, and there is no news.


def build_discord_news_unavailable():
    """Posted when the calendar can't load, so a feed problem never looks like a quiet day."""
    return {
        "title": "\U0001f4f0  Macro Calendar  |  " + datetime.now(ET).strftime("%a %b %d"),
        "description": "\u26a0\ufe0f **Calendar could not be loaded.** There may still be news today. "
                       "Check [Forex Factory](https://www.forexfactory.com/calendar) before you trade.",
        "color": 0xf59e0b,
        "footer": {"text": "Smokey Bias Bot  \u2022  Not financial advice."},
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def build_news_message(all_events):
    today_et = datetime.now(ET).date()
    today_str = today_et.strftime("%a %b %d")
    msg  = "--------------------\n"
    msg += "📰 <b>Macro Calendar | " + today_str + "</b>\n"
    msg += "--------------------\n"

    if not all_events:
        msg += "✅ No high/medium impact USD news today\n"
        msg += "--------------------\n"
        msg += "<i>Not financial advice.</i>"
        return msg

    has_kill_zone = False

    for date_key, events in all_events.items():
        is_today = date_key == today_str
        if is_today:
            msg += "🗓 <b>TODAY</b>\n"
        else:
            msg += "🗓 <b>" + date_key + "</b>\n"

        for e in events:
            if e["impact"] == "red":
                impact_icon = "🔴"
            else:
                impact_icon = "🟠"
            kz = " ⚡<b>KILL ZONE</b>" if e["during_kill_zone"] else ""
            if e["during_kill_zone"]:
                has_kill_zone = True
            msg += impact_icon + " <b>" + e["time"] + "</b>  " + e["event"] + kz + "\n"
            if is_today and (e["forecast"] != "-" or e["previous"] != "-"):
                msg += "   📊 F: " + e["forecast"] + "  P: " + e["previous"] + "\n"

        msg += "\n"

    msg += "--------------------\n"
    if has_kill_zone:
        msg += "⚠️ <b>News during NY Kill Zone - trade carefully</b>\n"
    msg += "<i>Not financial advice.</i>"
    return msg



def build_discord_news(all_events):
    """Build a Discord embed for the macro news calendar."""
    today_et  = datetime.now(ET).date()
    today_str = today_et.strftime("%a %b %d")

    if not all_events:
        return {
            "title": "\U0001f4f0  Macro Calendar  |  " + today_str,
            "description": "\u2705 No high/medium impact USD news today",
            "color": 0x22c55e,
            "footer": {"text": "Smokey Bias Bot  \u2022  Not financial advice."},
            "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    fields = []
    has_kill_zone = False
    for date_key, events in all_events.items():
        is_today = date_key == today_str
        field_name = "\U0001f4c5  TODAY" if is_today else "\U0001f4c5  " + date_key
        field_val = ""
        for e in events:
            impact_icon = "\U0001f534" if e["impact"] == "red" else "\U0001f7e0"
            kz = " \u26a1 **KILL ZONE**" if e["during_kill_zone"] else ""
            if e["during_kill_zone"]:
                has_kill_zone = True
            field_val += impact_icon + " **" + e["time"] + "** \u2014 " + e["event"] + kz + "\n"
            if is_today and (e["forecast"] != "-" or e["previous"] != "-"):
                field_val += "  \u2514 F: `" + e["forecast"] + "`  P: `" + e["previous"] + "`\n"
        fields.append({"name": field_name, "value": field_val.strip(), "inline": False})

    footer_text = "Smokey Bias Bot  \u2022  Not financial advice."
    if has_kill_zone:
        footer_text = "\u26a0\ufe0f  News during NY Kill Zone \u2014 trade carefully  \u2022  " + footer_text

    return {
        "title": "\U0001f4f0  Macro Calendar  |  " + today_str,
        "description": "High & medium impact USD events",
        "color": 0x3b82f6,
        "fields": fields,
        "footer": {"text": footer_text},
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def run_news_job():
    if job_already_ran("news"):
        print("  -> News already ran today, skipping")
        return
    mark_job_ran("news")
    print("\n[" + datetime.now(ET).strftime("%Y-%m-%d %H:%M ET") + "] Running macro news job...")
    try:
        all_events = get_forex_factory_news(days=3)
        for _ in range(3):
            if all_events is not None:
                break
            time.sleep(20)
            all_events = get_forex_factory_news(days=3)
        if all_events is None:
            send_telegram_text("Macro Calendar could not be loaded. There may still be news today. Check Forex Factory.")
            send_discord_embed(build_discord_news_unavailable(), webhook=DISCORD_WEBHOOK_NEWS, avatar_url=AVATAR_NEWS)
            send_error_alert("Macro calendar could not be loaded", "Forex Factory failed 4 times. A warning was posted instead.")
            return
        # Telegram (HTML)
        tg_msg = build_news_message(all_events)
        send_telegram_text(tg_msg)
        # Discord (embed)
        news_embed = build_discord_news(all_events)
        send_discord_embed(news_embed, webhook=DISCORD_WEBHOOK_NEWS, avatar_url=AVATAR_NEWS)
    except Exception as e:
        try:
            send_error_alert("News Error", e)
        except Exception:
            pass


# DATA FETCHING

def fetch_candles_yf(start_utc, end_utc, interval="1m"):
    """Fetch candles with fallback symbols. One attempt per symbol, no long waits."""
    for sym in [SYMBOL, "MNQ=F"]:
        try:
            ticker = yf.Ticker(sym)
            df = ticker.history(start=start_utc, end=end_utc, interval=interval)
            if not df.empty:
                if sym != SYMBOL:
                    print("  -> Using fallback symbol: " + sym)
                df = df.reset_index()
                return [{"open": float(r["Open"]), "high": float(r["High"]),
                         "low": float(r["Low"]), "close": float(r["Close"])} for _, r in df.iterrows()]
        except Exception as e:
            print("  -> " + sym + " error: " + str(e))
    return []


def get_vix():
    """Fetch current VIX level, with fallback for after-hours."""
    try:
        ticker = yf.Ticker("^VIX")
        # Try today first, then fall back to last 2 days
        for period in ["1d", "2d", "5d"]:
            df = ticker.history(period=period, interval="1h")
            if not df.empty:
                return round(float(df["Close"].iloc[-1]), 2)
    except Exception:
        pass
    return None

def build_vix_line(vix):
    """Return a one-liner sentiment note based on VIX level."""
    if vix is None:
        return ""
    if vix >= 30:
        return "\U0001f6a8 VIX **" + str(vix) + "** — High fear, expect wide ranges & whips. Size down."
    elif vix >= 20:
        return "\u26a0\ufe0f VIX **" + str(vix) + "** — Elevated volatility. Watch for news reactions."
    elif vix >= 15:
        return "\U0001f7e1 VIX **" + str(vix) + "** — Moderate vol. Normal conditions."
    else:
        return "\U0001f7e2 VIX **" + str(vix) + "** — Low vol. Tight ranges, grind likely."


def get_session_windows():
    now_et = datetime.now(ET)
    today_et = now_et.date()
    midnight = ET.localize(datetime(today_et.year, today_et.month, today_et.day, 0, 0))
    return {
        "midnight_open_utc": midnight.astimezone(UTC),
        "asia_start_utc": (midnight - timedelta(hours=6)).astimezone(UTC),
        "asia_end_utc": midnight.astimezone(UTC),
        "london_start_utc": midnight.astimezone(UTC),
        "london_end_utc": (midnight + timedelta(hours=5)).astimezone(UTC),
    }

def get_midnight_open(midnight_utc):
    """Try progressively wider windows to find the midnight open."""
    for interval, hours in [("1m", 0.5), ("1m", 1), ("5m", 1), ("5m", 2), ("15m", 3), ("60m", 6)]:
        candles = fetch_candles_yf(midnight_utc, midnight_utc + timedelta(hours=hours), interval)
        if candles:
            print("  -> Midnight open found using " + interval + " (" + str(hours) + "h window)")
            return candles[0]["open"]
    return None

def get_session_hl(start_utc, end_utc):
    candles = fetch_candles_yf(start_utc, end_utc, "1m")
    if not candles:
        return None, None, None
    return max(c["high"] for c in candles), min(c["low"] for c in candles), candles[-1]["close"]

def get_current_price():
    """Get the most recent NQ price, looking back up to 2 hours to handle after-hours gaps."""
    now_utc = datetime.now(UTC)
    # Try progressively wider windows to find last traded price
    for minutes in [10, 30, 60, 120]:
        candles = fetch_candles_yf(now_utc - timedelta(minutes=minutes), now_utc, "1m")
        if candles:
            print("  -> Price found looking back " + str(minutes) + " mins: " + str(candles[-1]["close"]))
            return candles[-1]["close"]
    # Last resort: use 5m candles over 4 hours
    candles = fetch_candles_yf(now_utc - timedelta(hours=4), now_utc, "5m")
    if candles:
        print("  -> Price found via 5m fallback: " + str(candles[-1]["close"]))
        return candles[-1]["close"]
    print("  -> Could not fetch current price")
    return None

def get_previous_day_hl():
    now_et = datetime.now(ET)
    today_et = now_et.date()
    midnight = ET.localize(datetime(today_et.year, today_et.month, today_et.day, 0, 0))
    prev_open = (midnight - timedelta(hours=30)).astimezone(UTC)
    prev_close = (midnight - timedelta(hours=1)).astimezone(UTC)
    candles = fetch_candles_yf(prev_open, prev_close, "60m")
    if not candles:
        return None, None
    return max(c["high"] for c in candles), min(c["low"] for c in candles)



def detect_15m_displacement(midnight_open):
    """
    Check 15M candles near the MO for displacement.
    Looks at the 2 hours leading into NY open (6-8 AM ET = 10:00-12:30 UTC).
    Returns dict with signal, icon, and description.
    """
    try:
        now_utc   = datetime.now(UTC)
        # Look at last 2.5 hours of 15M candles
        start_utc = now_utc - timedelta(hours=2, minutes=30)
        candles   = fetch_candles_yf(start_utc, now_utc, "15m")

        if not candles or len(candles) < 3:
            return {"signal": "none", "icon": "\u26aa", "detail": "Not enough 15M data"}

        # Displacement = candle body size relative to recent average
        bodies = [abs(c["close"] - c["open"]) for c in candles]
        avg_body = sum(bodies) / len(bodies) if bodies else 1
        displacement_threshold = avg_body * 1.5  # 50% larger than average = displacement

        # Check last 3 candles for displacement near MO
        recent = candles[-3:]
        bullish_disp = False
        bearish_disp = False
        disp_size    = 0
        disp_close   = None

        for c in recent:
            body = abs(c["close"] - c["open"])
            if body < displacement_threshold:
                continue
            # Bullish displacement: closes above MO with strong body
            if c["close"] > midnight_open and c["close"] > c["open"]:
                bullish_disp = True
                disp_size    = round(body)
                disp_close   = c["close"]
            # Bearish displacement: closes below MO with strong body
            elif c["close"] < midnight_open and c["close"] < c["open"]:
                bearish_disp = True
                disp_size    = round(body)
                disp_close   = c["close"]

        if bullish_disp:
            return {
                "signal":  "bullish",
                "icon":    "\U0001f7e2",
                "detail":  "Bullish displacement above MO (" + str(disp_size) + "pt candle, closed " + str(round(disp_close)) + ")",
            }
        elif bearish_disp:
            return {
                "signal":  "bearish",
                "icon":    "\U0001f534",
                "detail":  "Bearish displacement below MO (" + str(disp_size) + "pt candle, closed " + str(round(disp_close)) + ")",
            }
        else:
            # Check if price is just oscillating around MO (choppy)
            closes     = [c["close"] for c in recent]
            above_mo   = sum(1 for c in closes if c > midnight_open)
            below_mo   = sum(1 for c in closes if c < midnight_open)
            if above_mo > 0 and below_mo > 0:
                return {"signal": "choppy", "icon": "\u26aa", "detail": "Price oscillating around MO - no clear displacement"}
            elif above_mo == len(closes):
                return {"signal": "weak_bull", "icon": "\U0001f7e1", "detail": "Price above MO but no displacement candle yet"}
            else:
                return {"signal": "weak_bear", "icon": "\U0001f7e1", "detail": "Price below MO but no displacement candle yet"}
    except Exception as e:
        print("  -> 15M displacement error: " + str(e))
        return {"signal": "none", "icon": "\u26aa", "detail": "15M data unavailable"}


# iFVG DETECTION

def detect_ifvgs(current_price):
    now_utc = datetime.now(UTC)
    start_utc = now_utc - timedelta(hours=IFVG_LOOKBACK_H)
    candles = fetch_candles_yf(start_utc, now_utc, "60m")
    if len(candles) < 3:
        return []
    fvg_zones = []
    for i in range(2, len(candles)):
        c0, c2 = candles[i - 2], candles[i]
        if c0["high"] < c2["low"]:
            fvg_zones.append({"top": c2["low"], "bottom": c0["high"], "type": "bull_fvg", "formed_at": i})
        if c0["low"] > c2["high"]:
            fvg_zones.append({"top": c0["low"], "bottom": c2["high"], "type": "bear_fvg", "formed_at": i})
    ifvgs = []
    for fvg in fvg_zones:
        ifvg_type = None
        for j in range(fvg["formed_at"] + 1, len(candles)):
            close = candles[j]["close"]
            if fvg["type"] == "bull_fvg" and close < fvg["bottom"]:
                ifvg_type = "bear"
                break
            if fvg["type"] == "bear_fvg" and close > fvg["top"]:
                ifvg_type = "bull"
                break
        if not ifvg_type:
            continue
        zone_mid = (fvg["top"] + fvg["bottom"]) / 2
        dist = abs(current_price - zone_mid)
        if dist > IFVG_RANGE_PTS:
            continue
        ifvgs.append({
            "top": fvg["top"], "bottom": fvg["bottom"], "type": ifvg_type,
            "relation": "below" if ifvg_type == "bull" else "above",
            "target": "Buyside above" if ifvg_type == "bull" else "Sellside below",
            "dist": dist,
        })
    ifvgs.sort(key=lambda x: x["dist"])
    return ifvgs


# BIAS LOGIC

def detect_london_displacement(london_start_utc, london_end_utc, asia_high, asia_low):
    """
    Detect liquidity sweep + displacement in London session.
    Returns dict with sweep type, displacement strength, and target.
    """
    try:
        candles = fetch_candles_yf(london_start_utc, london_end_utc, "60m")
        if not candles or len(candles) < 3:
            return {"swept": None, "displaced": False, "detail": "Not enough London data", "target": None}

        # Calculate average body size for displacement threshold
        bodies = [abs(c["close"] - c["open"]) for c in candles]
        avg_body = sum(bodies) / len(bodies) if bodies else 1
        disp_threshold = avg_body * 1.5

        swept_asia_low  = False
        swept_asia_high = False
        bullish_disp    = False
        bearish_disp    = False
        disp_size       = 0

        # Check each candle for sweep + displacement
        for i, c in enumerate(candles):
            # Sweep of Asia Low (wick below)
            if c["low"] < asia_low and not swept_asia_low:
                swept_asia_low = True
            # Sweep of Asia High (wick above)
            if c["high"] > asia_high and not swept_asia_high:
                swept_asia_high = True

            # Check for strong displacement candle after sweep
            body = abs(c["close"] - c["open"])
            if body >= disp_threshold:
                if swept_asia_low and c["close"] > c["open"]:
                    # Bullish displacement after sweeping sellside
                    bullish_disp = True
                    disp_size    = round(body)
                elif swept_asia_high and c["close"] < c["open"]:
                    # Bearish displacement after sweeping buyside
                    bearish_disp = True
                    disp_size    = round(body)

        if swept_asia_low and bullish_disp:
            return {
                "swept":      "sellside",
                "displaced":  True,
                "direction":  "bullish",
                "detail":     "London swept Asia Low (" + fmt(asia_low) + ") → strong bullish displacement (" + str(disp_size) + "pts)",
                "target":     "buyside",
                "target_detail": "Targeting Asia High / London High",
            }
        elif swept_asia_high and bearish_disp:
            return {
                "swept":      "buyside",
                "displaced":  True,
                "direction":  "bearish",
                "detail":     "London swept Asia High (" + fmt(asia_high) + ") → strong bearish displacement (" + str(disp_size) + "pts)",
                "target":     "sellside",
                "target_detail": "Targeting Asia Low / London Low",
            }
        elif swept_asia_low and not bullish_disp:
            return {
                "swept":      "sellside",
                "displaced":  False,
                "direction":  "neutral",
                "detail":     "London swept Asia Low (" + fmt(asia_low) + ") but no strong displacement — wait for confirmation",
                "target":     None,
                "target_detail": None,
            }
        elif swept_asia_high and not bearish_disp:
            return {
                "swept":      "buyside",
                "displaced":  False,
                "direction":  "neutral",
                "detail":     "London swept Asia High (" + fmt(asia_high) + ") but no strong displacement — wait for confirmation",
                "target":     None,
                "target_detail": None,
            }
        else:
            return {
                "swept":      None,
                "displaced":  False,
                "direction":  "neutral",
                "detail":     "London inside Asia range — no liquidity sweep",
                "target":     None,
                "target_detail": None,
            }
    except Exception as e:
        print("  -> London displacement error: " + str(e))
        return {"swept": None, "displaced": False, "direction": "neutral", "detail": "London analysis unavailable", "target": None, "target_detail": None}


def compute_bias(midnight_open, current_price, asia_high, asia_low,
                 london_high, london_low, london_close=None,
                 london_sweep=None):
    """
    ICT-based bias using liquidity sweep + displacement logic.
    london_sweep = result from detect_london_displacement()
    """
    signals = {}
    score   = 0

    # ── Signal 1: Midnight Open ───────────────────────────────────────────────
    if current_price > midnight_open:
        signals["midnight_open"] = ("+1", "BULL", "Price " + fmt(current_price) + " > MO " + fmt(midnight_open) + " — above midnight open")
        score += 1
    elif current_price < midnight_open:
        signals["midnight_open"] = ("-1", "BEAR", "Price " + fmt(current_price) + " < MO " + fmt(midnight_open) + " — below midnight open")
        score -= 1
    else:
        signals["midnight_open"] = (" 0", "NEUT", "Price at MO " + fmt(midnight_open))

    # ── Signal 2: London Sweep + Displacement (primary signal) ───────────────
    if london_sweep and london_sweep.get("displaced"):
        if london_sweep["direction"] == "bullish":
            signals["london_sweep"] = ("+2", "BULL", london_sweep["detail"])
            score += 2  # double weight — this is the main signal
        elif london_sweep["direction"] == "bearish":
            signals["london_sweep"] = ("-2", "BEAR", london_sweep["detail"])
            score -= 2
    elif london_sweep and london_sweep.get("swept") and not london_sweep.get("displaced"):
        # Sweep with no displacement = wait, neutral
        signals["london_sweep"] = (" 0", "NEUT", london_sweep["detail"])
    else:
        # No sweep = check basic London range break as weak signal
        if london_high > asia_high:
            signals["london_sweep"] = ("+1", "BULL", "London broke above Asia High (" + fmt(london_high) + ") — no sweep/displacement")
            score += 1
        elif london_low < asia_low:
            signals["london_sweep"] = ("-1", "BEAR", "London broke below Asia Low (" + fmt(london_low) + ") — no sweep/displacement")
            score -= 1
        else:
            signals["london_sweep"] = (" 0", "NEUT", "London inside Asia range — no directional signal")

    # ── Determine overall bias ────────────────────────────────────────────────
    if score >= 3:
        overall, direction = "BULLISH", "bullish"
        grade = "A"
    elif score == 2:
        overall, direction = "BULLISH", "bullish"
        grade = "B"
    elif score <= -3:
        overall, direction = "BEARISH", "bearish"
        grade = "A"
    elif score == -2:
        overall, direction = "BEARISH", "bearish"
        grade = "B"
    elif score == 1:
        overall, direction = "LEANING BULLISH", "bullish"
        grade = "C"
    elif score == -1:
        overall, direction = "LEANING BEARISH", "bearish"
        grade = "C"
    else:
        overall, direction = "NEUTRAL / NO TRADE", "neutral"
        grade = "D"

    # ── Target level ─────────────────────────────────────────────────────────
    if london_sweep and london_sweep.get("target_detail"):
        target_detail = london_sweep["target_detail"]
    elif direction == "bullish":
        target_detail = "Targeting buyside above — Asia High / London High"
    elif direction == "bearish":
        target_detail = "Targeting sellside below — Asia Low / London Low"
    else:
        target_detail = "No clear target — wait for NY confirmation"

    return {
        "overall":       overall,
        "score":         score,
        "signals":       signals,
        "direction":     direction,
        "grade":         grade,
        "target_detail": target_detail,
        "london_sweep":  london_sweep,
    }


# MESSAGE BUILDERS

def build_morning_caption(current_price, midnight_open, asia_high, asia_low,
                          london_high, london_low, pdh, pdl, bias, ifvgs):
    date_str = datetime.now(ET).strftime("%a %b %d")
    score_str = ("+" if bias["score"] > 0 else "") + str(bias["score"]) + "/3"

    grade = bias.get("grade", "C")
    if grade == "A" and ifvgs:
        grade = "A+"

    dow = datetime.now(ET).strftime("%A")
    dow_notes = {
        "Monday":    "Mon - Watch for manipulation",
        "Tuesday":   "Tue - Typical delivery day",
        "Wednesday": "Wed - Typical delivery day",
        "Thursday":  "Thu - Typical delivery day",
        "Friday":    "Fri - Watch for reversals",
    }
    dow_note = dow_notes.get(dow, "")
    bias_icon = "🟢" if "BULLISH" in bias["overall"] else "🔴" if "BEARISH" in bias["overall"] else "⚪"
    vote_icons = {"+2": "🟢", "+1": "🟢", "-1": "🔴", "-2": "🔴", "0": "⚪"}

    msg  = "--------------------\n"
    msg += "📊 <b>NQ1! Daily Bias | " + date_str + "</b>\n"
    if dow_note:
        msg += "<i>" + dow_note + "</i>\n"
    msg += "--------------------\n"
    msg += bias_icon + " <b>" + bias["overall"] + "</b>  |  " + score_str + "  |  Grade: <b>" + grade + "</b>\n"
    msg += "--------------------\n"
    msg += "📍 Price:   <b>" + fmt(current_price) + "</b>\n"
    msg += "🕛 MO:      <b>" + fmt(midnight_open) + "</b>\n"
    if pdh and pdl:
        msg += "📅 PDH:     <b>" + fmt(pdh) + "</b>   PDL: <b>" + fmt(pdl) + "</b>\n"
    msg += "🌏 Asia:    H <b>" + fmt(asia_high) + "</b>  L <b>" + fmt(asia_low) + "</b>\n"
    msg += "🌍 London:  H <b>" + fmt(london_high) + "</b>  L <b>" + fmt(london_low) + "</b>\n"
    msg += "--------------------\n"
    msg += "<b>Signal Breakdown:</b>\n"
    labels = {"midnight_open": "MO          ", "london_sweep": "London Sweep"}
    for key, (vote, direction, detail) in bias["signals"].items():
        icon = vote_icons.get(vote.strip(), "⚪")
        tg_detail = detail.replace(">", "&gt;").replace("<", "&lt;")
        msg += icon + " " + labels[key] + " <i>" + tg_detail + "</i>\n"
    # Target
    if bias.get("target_detail"):
        msg += "\U0001f3af <b>Target:</b> <i>" + bias["target_detail"] + "</i>\n"
    msg += "--------------------\n"
    msg += "<b>1H iFVGs +/-" + str(IFVG_RANGE_PTS) + "pts:</b>\n"
    if not ifvgs:
        msg += "• None nearby\n"
    else:
        for z in ifvgs:
            zone_icon = "🟩" if z["relation"] == "below" else "🟥"
            side = "Support (up)" if z["relation"] == "below" else "Resistance (down)"
            msg += zone_icon + " " + fmt(z["bottom"]) + " - " + fmt(z["top"]) + "  " + side + "  (" + str(round(z["dist"])) + "pts)\n"
            msg += "   " + z["target"] + "\n"
    msg += "--------------------\n"
    msg += "<i>Not financial advice.</i>"
    return msg


def build_nyo_message(current_price, bias, midnight_open,
                      asia_high, asia_low, london_high, london_low, pdh, pdl):
    date_str = datetime.now(ET).strftime("%a %b %d")
    direction = bias["direction"]
    mo = midnight_open

    if direction == "bullish":
        respecting = current_price > mo
        status = "Bias respected - price holding above MO" if respecting else "Bias challenged - price below MO"
    elif direction == "bearish":
        respecting = current_price < mo
        status = "Bias respected - price holding below MO" if respecting else "Bias challenged - price above MO"
    else:
        status = "Neutral bias - no directional expectation"

    def dist_label(price, level, name):
        diff = price - level
        arrow = "above" if diff > 0 else "below"
        return name + ": " + fmt(level) + " (" + str(round(abs(diff))) + "pts " + arrow + ")"

    bias_icon = "🟢" if "BULLISH" in bias["overall"] else "🔴" if "BEARISH" in bias["overall"] else "⚪"
    status_icon = "✅" if "respected" in status else "⚠️" if "challenged" in status else "⚪"

    msg  = "--------------------\n"
    msg += "🔔 <b>NYO Update | " + date_str + "</b>\n"
    msg += "--------------------\n"
    msg += bias_icon + " <b>" + bias["overall"] + "</b>  |  📍 <b>" + fmt(current_price) + "</b>\n"
    msg += status_icon + " " + status + "\n"
    msg += "--------------------\n"
    msg += "<b>Price vs Key Levels:</b>\n"
    msg += "🕛 " + dist_label(current_price, mo, "MO") + "\n"
    if pdh and pdl:
        msg += "📅 " + dist_label(current_price, pdh, "PDH") + "\n"
        msg += "📅 " + dist_label(current_price, pdl, "PDL") + "\n"
    msg += "🌏 " + dist_label(current_price, asia_high, "Asia H") + "\n"
    msg += "🌏 " + dist_label(current_price, asia_low, "Asia L") + "\n"
    msg += "🌍 " + dist_label(current_price, london_high, "London H") + "\n"
    msg += "🌍 " + dist_label(current_price, london_low, "London L") + "\n"
    msg += "--------------------\n"
    msg += "⏰ <i>NY Kill Zone: 7-10 AM ET</i>\n"
    msg += "<i>Not financial advice.</i>"
    return msg


def build_nyo_message_with_ifvgs(current_price, bias, midnight_open,
                                  asia_high, asia_low, london_high, london_low,
                                  pdh, pdl, ifvgs):
    """NYO message with iFVGs included."""
    base = build_nyo_message(current_price, bias, midnight_open,
                              asia_high, asia_low, london_high, london_low, pdh, pdl)
    if not ifvgs:
        return base

    ifvg_section = "--------------------\n"
    ifvg_section += "<b>1H iFVGs +/-" + str(IFVG_RANGE_PTS) + "pts:</b>\n"
    for z in ifvgs:
        zone_icon = "🟩" if z["relation"] == "below" else "🟥"
        side = "Support (up)" if z["relation"] == "below" else "Resistance (down)"
        ifvg_section += zone_icon + " " + fmt(z["bottom"]) + " - " + fmt(z["top"]) + "  " + side + "  (" + str(round(z["dist"])) + "pts)\n"
        ifvg_section += "   " + z["target"] + "\n"

    insert_before = "--------------------\n⏰"
    base = base.replace(insert_before, ifvg_section + insert_before)
    return base


def build_eod_message(bias_direction, delivered, current_price, midnight_open, winrate_data):
    date_str = datetime.now(ET).strftime("%a %b %d")
    result = "DELIVERED" if delivered else "FAILED"
    wins = winrate_data["wins"]
    losses = winrate_data["losses"]
    neutrals = winrate_data["neutrals"]
    total = wins + losses
    pct = round(wins / total * 100) if total > 0 else 0
    streak = "".join(r["result"] for r in winrate_data["history"][-10:])

    msg = "<b>EOD Score - " + date_str + "</b>\n"
    msg += "Bias: <b>" + bias_direction.upper() + "</b> - " + result + "\n"
    msg += "Close: <b>" + fmt(current_price) + "</b>  MO: <b>" + fmt(midnight_open) + "</b>\n"
    msg += "---------------------\n"
    msg += "<b>Win Rate: " + str(pct) + "%</b> (" + str(wins) + "W / " + str(losses) + "L / " + str(neutrals) + "N)\n"
    msg += "Last 10: " + streak + "\n"
    msg += "<i>Not financial advice.</i>"
    return msg


# CHART SCREENSHOT

def take_chart_screenshot():
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    except ImportError:
        print("Playwright not installed")
        return None

    print("  -> Launching headless browser...")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=[
                "--no-sandbox", "--disable-setuid-sandbox",
                "--disable-dev-shm-usage", "--disable-gpu",
            ])
            context = browser.new_context(viewport={"width": 1600, "height": 900}, device_scale_factor=2)
            page = context.new_page()

            if TV_USERNAME and TV_PASSWORD:
                print("  -> Logging into TradingView...")
                page.goto("https://www.tradingview.com/accounts/signin/", wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2000)
                for sel in ["[data-name='accept-cookies']", "button:has-text('Got it')", "button:has-text('Accept all')"]:
                    try:
                        btn = page.query_selector(sel)
                        if btn:
                            btn.click()
                            page.wait_for_timeout(500)
                    except Exception:
                        pass
                try:
                    email_btn = page.query_selector("button[name='Email']") or page.query_selector("text=Email")
                    if email_btn:
                        email_btn.click()
                        page.wait_for_timeout(1000)
                except Exception:
                    pass
                try:
                    page.fill("input[name='username']", TV_USERNAME)
                    page.wait_for_timeout(500)
                    page.fill("input[name='password']", TV_PASSWORD)
                    page.wait_for_timeout(500)
                    page.keyboard.press("Enter")
                    page.wait_for_timeout(4000)
                except Exception as e:
                    print("Login failed: " + str(e))

            print("  -> Loading chart...")
            page.goto(TV_CHART_URL, wait_until="domcontentloaded", timeout=30000)
            try:
                page.wait_for_selector("canvas", timeout=20000)
                page.wait_for_timeout(6000)
            except PWTimeout:
                pass
            for sel in ["[data-name='accept-cookies']", "button:has-text('Got it')", "button:has-text('Accept')"]:
                try:
                    btn = page.query_selector(sel)
                    if btn:
                        btn.click()
                        page.wait_for_timeout(500)
                except Exception:
                    pass
            try:
                chart = page.query_selector(".chart-container") or page.query_selector("canvas")
                if chart:
                    chart.screenshot(path=str(SCREENSHOT_PATH))
                else:
                    page.screenshot(path=str(SCREENSHOT_PATH))
            except Exception:
                page.screenshot(path=str(SCREENSHOT_PATH))
            browser.close()
            print("  -> Screenshot saved.")
            return SCREENSHOT_PATH
    except Exception as e:
        print("Screenshot failed: " + str(e))
        return None


def compress_screenshot(image_path):
    try:
        from PIL import Image, ImageDraw, ImageFont
        compressed_path = Path("/tmp/nq_chart_compressed.jpg")
        img = Image.open(image_path).convert("RGB")
        max_width = 1280
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, int(img.height * ratio)), Image.LANCZOS)

        try:
            draw = ImageDraw.Draw(img)
            watermark = "Smokey Bias | t.me/SmokeyNQBot"
            font_size = max(16, img.width // 50)
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
            except Exception:
                font = ImageFont.load_default()

            bbox = draw.textbbox((0, 0), watermark, font=font)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]

            x = img.width - text_w - 15
            y = img.height - text_h - 15

            draw.text((x+2, y+2), watermark, font=font, fill=(0, 0, 0, 180))
            draw.text((x, y), watermark, font=font, fill=(255, 255, 255, 230))
        except Exception as e:
            print("  -> Watermark failed: " + str(e))

        img.save(compressed_path, "JPEG", quality=85, optimize=True)
        return compressed_path
    except Exception as e:
        print("Compression failed: " + str(e))
        return image_path


# TELEGRAM

def send_telegram_photo(image_path, caption):
    if not TELEGRAM_ENABLED:
        return
    if not image_path or not image_path.exists():
        print("  -> No screenshot file found, sending text only")
        send_telegram_text(caption)
        return
    if image_path.stat().st_size < 1000:
        print("  -> Screenshot file too small (" + str(image_path.stat().st_size) + " bytes), sending text only")
        send_telegram_text(caption)
        return

    compressed = compress_screenshot(image_path)

    if not compressed.exists() or compressed.stat().st_size < 1000:
        print("  -> Compressed file invalid, sending text only")
        send_telegram_text(caption)
        return

    safe_caption = caption
    if len(safe_caption) > 1024:
        safe_caption = safe_caption[:1020] + "..."

    url = "https://api.telegram.org/bot" + TELEGRAM_BOT_TOKEN + "/sendPhoto"
    for chat_id in [TELEGRAM_CHAT_ID, TELEGRAM_CHANNEL_ID]:
        if not chat_id:
            continue
        try:
            with open(compressed, "rb") as img:
                resp = requests.post(url, data={
                    "chat_id": chat_id,
                    "caption": safe_caption,
                    "parse_mode": "HTML",
                }, files={"photo": img}, timeout=30)
                if not resp.ok:
                    print("  -> Photo send failed: " + resp.text)
                    with open(compressed, "rb") as img2:
                        resp2 = requests.post(url, data={
                            "chat_id": chat_id,
                            "caption": safe_caption[:1024],
                        }, files={"photo": img2}, timeout=30)
                        if not resp2.ok:
                            send_telegram_text(safe_caption)
                    return
        except Exception as e:
            print("  -> Photo send error: " + str(e))
            send_telegram_text(safe_caption)
            return
    print("[" + datetime.now(ET).strftime("%H:%M:%S ET") + "] Photo sent.")

def send_telegram_text(message):
    if not TELEGRAM_ENABLED:
        return
    url = "https://api.telegram.org/bot" + TELEGRAM_BOT_TOKEN + "/sendMessage"
    for chat_id in [TELEGRAM_CHAT_ID, TELEGRAM_CHANNEL_ID]:
        if not chat_id:
            continue
        try:
            requests.post(url, json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "HTML",
            }, timeout=10).raise_for_status()
        except Exception as e:
            print("  -> Text send error: " + str(e))
    print("[" + datetime.now(ET).strftime("%H:%M:%S ET") + "] Text sent.")


def send_teaser(bias_overall, grade, date_str):
    """Send a short teaser to the free channel to create FOMO."""
    if not TELEGRAM_FREE_CHANNEL:
        return
    msg  = "📊 <b>NQ1! Daily Bias | " + date_str + "</b>\n"
    msg += "--------------------\n"
    msg += "<b>" + bias_overall + "</b> | Grade: <b>" + grade + "</b>\n"
    msg += "--------------------\n"
    msg += "Full analysis + chart + iFVG levels in premium channel\n"
    msg += "Join: @SmokeyNQBot\n"
    msg += "<i>Not financial advice.</i>"
    url = "https://api.telegram.org/bot" + TELEGRAM_BOT_TOKEN + "/sendMessage"
    try:
        requests.post(url, json={
            "chat_id": TELEGRAM_FREE_CHANNEL,
            "text": msg,
            "parse_mode": "HTML",
        }, timeout=10)
        print("[" + datetime.now(ET).strftime("%H:%M:%S ET") + "] Teaser sent to free channel.")
    except Exception as e:
        print("  -> Teaser send error: " + str(e))


def strip_html(text):
    """Convert Telegram HTML to Discord markdown."""
    import re
    text = re.sub(r"<b>(.*?)</b>", r"****", text, flags=re.DOTALL)
    text = re.sub(r"<i>(.*?)</i>", r"**", text, flags=re.DOTALL)
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def send_discord_embed(embed, image_path=None, webhook=None, avatar_url=None):
    """Send a Discord embed via webhook, with optional image attachment."""
    url = webhook or DISCORD_WEBHOOK_BIAS
    if not url:
        return
    try:
        payload = {"embeds": [embed]}
        if avatar_url:
            payload["avatar_url"] = avatar_url
        if image_path and Path(image_path).exists() and Path(image_path).stat().st_size > 1000:
            compressed = compress_screenshot(Path(image_path))
            embed["image"] = {"url": "attachment://chart.jpg"}
            with open(compressed, "rb") as img:
                resp = requests.post(
                    url,
                    data={"payload_json": json.dumps(payload)},
                    files={"file": ("chart.jpg", img, "image/jpeg")},
                    timeout=30,
                )
        else:
            resp = _post_with_retry(url, json=payload, timeout=10, label="Discord embed")
        if resp is None or not resp.ok:
            code = "no response" if resp is None else "HTTP " + str(resp.status_code)
            send_error_alert("Discord post did not go through", str(embed.get("title", "")) + " (" + code + ")")
            return
        print("[" + datetime.now(ET).strftime("%H:%M:%S ET") + "] Discord embed sent.")
    except Exception as e:
        print("  -> Discord embed send error: " + type(e).__name__)
        send_error_alert("Discord post did not go through", str(embed.get("title", "")) + " (" + type(e).__name__ + ")")


def _post_with_retry(url, *, json=None, data=None, files=None, timeout=10, max_attempts=3, label="Discord"):
    """POST to a webhook with retry + backoff. Returns the Response or None.

    - Retries on network errors and 5xx responses (transient).
    - Honors Discord 429 rate limits using the retry_after value.
    - Does NOT retry on other 4xx (those are our bug, not transient).
    Never raises; logs and returns None if all attempts fail.
    """
    backoff = 2
    for attempt in range(1, max_attempts + 1):
        try:
            resp = requests.post(url, json=json, data=data, files=files, timeout=timeout)
            if resp.status_code == 429:
                try:
                    retry_after = float(resp.json().get("retry_after", backoff))
                except Exception:
                    retry_after = backoff
                print("  -> " + label + " rate limited, waiting " + str(retry_after) + "s")
                time.sleep(min(retry_after, 30))
                continue
            if 500 <= resp.status_code < 600:
                print("  -> " + label + " server error " + str(resp.status_code) + " (attempt " + str(attempt) + "/" + str(max_attempts) + ")")
                if attempt < max_attempts:
                    time.sleep(backoff); backoff *= 2
                    continue
                return resp
            return resp  # 2xx or non-retryable 4xx
        except Exception as e:
            print("  -> " + label + " network error (attempt " + str(attempt) + "/" + str(max_attempts) + "): " + str(e))
            if attempt < max_attempts:
                time.sleep(backoff); backoff *= 2
                continue
            return None
    return None


# ── Website bias feed (smokeynq.com landing page card) ───────────────────────
# Set BIAS_PUSH_SECRET on BOTH Railway services (same value). If it's unset
# here, pushing is skipped. A failed push never affects Discord/X posts.
SITE_BIAS_URL    = os.getenv("SITE_BIAS_URL", "https://smokeynq.com/api/bias")
BIAS_PUSH_SECRET = os.getenv("BIAS_PUSH_SECRET", "")

# SmokeyNQ island dashboard, e.g. https://your-logger.up.railway.app/bias
# Uses the same BIAS_PUSH_SECRET. If unset, the island push is skipped.
ISLAND_BIAS_URL  = os.getenv("ISLAND_BIAS_URL", "")


def push_to_island(payload):
    """Send a bias update to the island. Never raises, never affects posts."""
    if not ISLAND_BIAS_URL or not BIAS_PUSH_SECRET:
        return
    try:
        body = dict(payload)
        body["date"] = datetime.now(ET).strftime("%Y-%m-%d")
        resp = requests.post(ISLAND_BIAS_URL, json=body,
                             headers={"X-Bias-Secret": BIAS_PUSH_SECRET}, timeout=8)
        print("  -> Island push (" + str(body.get("kind")) + "): " + str(resp.status_code))
    except Exception as e:
        print("  -> Island push failed: " + str(e))


def push_to_site(payload):
    push_to_island(payload)
    if not BIAS_PUSH_SECRET:
        print("  -> Site push skipped (BIAS_PUSH_SECRET not set)")
        return
    try:
        payload["date"] = datetime.now(ET).strftime("%Y-%m-%d")
        resp = requests.post(SITE_BIAS_URL, json=payload,
                             headers={"X-Bias-Secret": BIAS_PUSH_SECRET}, timeout=8)
        print("  -> Site push (" + str(payload.get("kind")) + "): " + str(resp.status_code))
    except Exception as e:
        print("  -> Site push failed: " + str(e))


def send_error_alert(label, err):
    """Post a job failure to the #bot-errors Discord webhook.
    Falls back to a plain log line if no webhook is configured. Never raises."""
    msg = "[" + datetime.now(ET).strftime("%Y-%m-%d %H:%M ET") + "] " + label + ": " + str(err)
    print("  -> ERROR ALERT: " + msg)
    if not DISCORD_WEBHOOK_ERRORS:
        return
    try:
        embed = {
            "title": "\u26a0\ufe0f " + label,
            "description": "```" + str(err)[:1800] + "```",
            "color": 0xE74C3C,
            "footer": {"text": "SmokeyNQ bot \u2022 automated error alert"},
            "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        _post_with_retry(
            DISCORD_WEBHOOK_ERRORS,
            json={"username": "SmokeyNQ Errors", "embeds": [embed]},
            timeout=10, label="Error alert",
        )
    except Exception as e:
        print("  -> Failed to send error alert: " + str(e))


def send_discord_raw(content, image_path=None, webhook=None):
    """Send a plain text message to Discord webhook (used for news/EOD)."""
    url = webhook or DISCORD_WEBHOOK_BIAS
    if not url:
        return
    try:
        if len(content) > 2000:
            content = content[:1997] + "..."
        if image_path and Path(image_path).exists() and Path(image_path).stat().st_size > 1000:
            with open(image_path, "rb") as img:
                requests.post(url, data={"content": content},
                    files={"file": ("chart.jpg", img, "image/jpeg")}, timeout=30)
        else:
            _post_with_retry(url, json={"content": content}, timeout=10, label="Discord")
        print("[" + datetime.now(ET).strftime("%H:%M:%S ET") + "] Discord sent.")
    except Exception as e:
        print("  -> Discord send error: " + str(e))


def build_discord_morning(current_price, midnight_open, asia_high, asia_low,
                          london_high, london_low, pdh, pdl, bias, ifvgs):
    """Build a polished Discord embed for the morning bias post."""
    date_str  = datetime.now(ET).strftime("%a %b %d")
    score_str = ("+" if bias["score"] > 0 else "") + str(bias["score"]) + "/3"
    grade     = bias.get("grade", "C")
    if grade == "A" and ifvgs:
        grade = "A+"

    dow = datetime.now(ET).strftime("%A")
    dow_notes = {
        "Monday":    "Mon — Watch for manipulation",
        "Tuesday":   "Tue — Typical delivery day",
        "Wednesday": "Wed — Typical delivery day",
        "Thursday":  "Thu — Typical delivery day",
        "Friday":    "Fri — Watch for reversals",
    }
    dow_note = dow_notes.get(dow, "")

    if "BULLISH" in bias["overall"]:
        color     = 0x22c55e
        bias_icon = "🟢"
    elif "BEARISH" in bias["overall"]:
        color     = 0xe74c3c
        bias_icon = "🔴"
    else:
        color     = 0x95a5a6
        bias_icon = "⚪"

    vote_icons = {"+2": "🟢", "+1": "🟢", "-1": "🔴", "-2": "🔴", "0": "⚪"}

    description  = bias_icon + " **" + bias["overall"] + "**"
    description += "   Score: **" + score_str + "**   Grade: **" + grade + "**"
    if dow_note:
        description += "\n> *" + dow_note + "*"

    levels_val  = "\U0001f4cd Price  **" + fmt(current_price) + "**\n"
    levels_val += "\U0001f55b MO      **" + fmt(midnight_open) + "**\n"
    if pdh and pdl:
        levels_val += "\U0001f4c5 PDH    **" + fmt(pdh) + "**\n"
        levels_val += "\U0001f4c5 PDL     **" + fmt(pdl) + "**"

    sessions_val  = "\U0001f30f Asia H  **" + fmt(asia_high) + "**\n"
    sessions_val += "\U0001f30f Asia L   **" + fmt(asia_low) + "**\n"
    sessions_val += "\U0001f30d Lon H   **" + fmt(london_high) + "**\n"
    sessions_val += "\U0001f30d Lon L    **" + fmt(london_low) + "**"

    labels = {"midnight_open": "MO          ", "london_sweep": "London Sweep"}
    signals_val = ""
    for key, (vote, direction, detail) in bias["signals"].items():
        icon = vote_icons.get(vote.strip(), "⚪")
        signals_val += icon + " **" + labels[key].strip() + "** — " + detail + "\n"
    signals_val = signals_val.strip()

    if not ifvgs:
        ifvg_val = "*No iFVGs within 100pts*"
    else:
        ifvg_val = ""
        for z in ifvgs:
            if z["relation"] == "below":
                zone_icon = "🟩"
                side      = "Support ↑"
            else:
                zone_icon = "🟥"
                side      = "Resistance ↓"
            ifvg_val += zone_icon + " **" + fmt(z["bottom"]) + " – " + fmt(z["top"]) + "** " + side + "  *(" + str(round(z["dist"])) + "pts away)*\n"
        ifvg_val = ifvg_val.strip()

    vix      = get_vix()
    vix_line = build_vix_line(vix)
    if vix_line:
        description += "\n" + vix_line

    # 15M displacement check
    disp = detect_15m_displacement(midnight_open)

    # Verse of the day — top field
    votd_field = []
    try:
        _ref, _text = get_verse_of_the_day()
        votd_val = "*\"" + _text + "\"*\n**— " + _ref + "**"
        votd_field = [{"name": "✝️  Verse of the Day", "value": votd_val, "inline": False}]
    except Exception:
        pass

    embed = {
        "title": "📊  NQ1! Daily Bias  |  " + date_str,
        "description": description,
        "color": color,
        "fields": votd_field + [
            {"name": "📌  Key Levels",  "value": levels_val,   "inline": True},
            {"name": "🌅  Sessions",    "value": sessions_val, "inline": True},
            {"name": "🔍  Signal Breakdown", "value": signals_val, "inline": False},
            {"name": "🎯  Target", "value": bias.get("target_detail", "No clear target"), "inline": False},
            {"name": "⚡  1H iFVGs ±" + str(IFVG_RANGE_PTS) + "pts", "value": ifvg_val, "inline": False},
            {"name": "🕯  15M Confirmation", "value": disp["icon"] + " " + disp["detail"], "inline": False},
        ],
        "footer": {"text": "Smokey Bias Bot  •  Not financial advice."},
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return embed


def build_discord_nyo(current_price, bias, midnight_open,
                      asia_high, asia_low, london_high, london_low, pdh, pdl, ifvgs):
    """Build a polished Discord embed for the NYO update."""
    date_str  = datetime.now(ET).strftime("%a %b %d")
    direction = bias["direction"]
    mo        = midnight_open

    if "BULLISH" in bias["overall"]:
        color     = 0x22c55e
        bias_icon = "🟢"
    elif "BEARISH" in bias["overall"]:
        color     = 0xe74c3c
        bias_icon = "🔴"
    else:
        color     = 0x95a5a6
        bias_icon = "⚪"

    if direction == "bullish":
        respecting = current_price > mo
        status     = "✅ **Bias respected** — price holding above MO" if respecting else "⚠️ **Bias challenged** — price below MO"
    elif direction == "bearish":
        respecting = current_price < mo
        status     = "✅ **Bias respected** — price holding below MO" if respecting else "⚠️ **Bias challenged** — price above MO"
    else:
        status = "⚪ **Neutral** — no directional expectation"

    def dist_label(price, level, name):
        diff  = price - level
        arrow = "↑" if diff > 0 else "↓"
        return "`" + name + "` **" + fmt(level) + "**  " + arrow + " " + str(round(abs(diff))) + "pts"

    levels_val  = dist_label(current_price, mo, "MO     ") + "\n"
    if pdh and pdl:
        levels_val += dist_label(current_price, pdh, "PDH    ") + "\n"
        levels_val += dist_label(current_price, pdl, "PDL    ") + "\n"
    levels_val += dist_label(current_price, asia_high, "Asia H ") + "\n"
    levels_val += dist_label(current_price, asia_low,  "Asia L ") + "\n"
    levels_val += dist_label(current_price, london_high, "Lon H  ") + "\n"
    levels_val += dist_label(current_price, london_low,  "Lon L  ")

    ifvg_val = ""
    if ifvgs:
        for z in ifvgs:
            if z["relation"] == "below":
                zone_icon = "🟩"
                side      = "Support ↑"
            else:
                zone_icon = "🟥"
                side      = "Resistance ↓"
            ifvg_val += zone_icon + " **" + fmt(z["bottom"]) + " – " + fmt(z["top"]) + "** " + side + "  *(" + str(round(z["dist"])) + "pts away)*\n"
        ifvg_val = ifvg_val.strip()

    fields = [
        {"name": "📋  Status", "value": status, "inline": False},
        {"name": "📍  Price vs Key Levels", "value": levels_val, "inline": False},
    ]
    if ifvg_val:
        fields.append({"name": "⚡  1H iFVGs ±" + str(IFVG_RANGE_PTS) + "pts", "value": ifvg_val, "inline": False})
    fields.append({"name": "⏰  NY Kill Zone", "value": "**7:00 – 10:00 AM ET** — trade carefully", "inline": False})

    embed = {
        "title": "🔔  NYO Update  |  " + date_str,
        "description": bias_icon + " **" + bias["overall"] + "**   📍 **" + fmt(current_price) + "**",
        "color": color,
        "fields": fields,
        "footer": {"text": "Smokey Bias Bot  •  Not financial advice."},
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return embed


def send_discord(message, image_path=None):
    """Legacy - converts HTML and sends. Used for text-only messages."""
    if not DISCORD_WEBHOOK:
        return
    try:
        discord_msg = strip_html(message)
        if len(discord_msg) > 2000:
            discord_msg = discord_msg[:1997] + "..."
        if image_path and Path(image_path).exists() and Path(image_path).stat().st_size > 1000:
            with open(image_path, "rb") as img:
                requests.post(DISCORD_WEBHOOK, data={"content": discord_msg},
                    files={"file": ("chart.jpg", img, "image/jpeg")}, timeout=30)
        else:
            requests.post(DISCORD_WEBHOOK, json={"content": discord_msg}, timeout=10)
        print("[" + datetime.now(ET).strftime("%H:%M:%S ET") + "] Discord sent.")
    except Exception as e:
        print("  -> Discord send error: " + str(e))



def send_tweet(text):
    """Send draft tweet to #x-drafts Discord channel for easy copy-paste posting."""
    if not XDRAFTS_ENABLED:
        return
    if DISCORD_WEBHOOK_XDRAFTS:
        try:
            draft_msg = "**\U0001f426 X Draft \u2014 ready to copy & post:**\n" + "```" + "\n" + text + "\n" + "```"
            _post_with_retry(DISCORD_WEBHOOK_XDRAFTS, json={"content": draft_msg}, timeout=10, label="X draft")
            print("[" + datetime.now(ET).strftime("%H:%M:%S ET") + "] X draft posted to Discord.")
        except Exception as e:
            print("  -> X draft error: " + str(e))



def build_bias_tweet(current_price, midnight_open, asia_high, asia_low,
                     london_high, london_low, bias, ifvgs, vix):
    date_str  = datetime.now(ET).strftime("%a %b %d")
    score_str = ("+" if bias["score"] > 0 else "") + str(bias["score"]) + "/3"
    grade     = bias.get("grade", "C")
    if grade == "A" and ifvgs:
        grade = "A+"
    bias_icon = "\U0001f7e2" if "BULLISH" in bias["overall"] else "\U0001f534" if "BEARISH" in bias["overall"] else "\u26aa"
    london_signal = bias["signals"].get("london_break", (" 0", "NEUT", "London inside Asia range"))
    import re
    why_line = re.sub(r"\s*\([^)]*\)", "", london_signal[2]).strip()

    lines = []
    lines.append("\U0001f4ca NQ Bias | " + date_str)
    lines.append("")
    lines.append(bias_icon + " " + bias["overall"] + " | " + score_str + " | Grade: " + grade)
    lines.append("Why: " + why_line)
    if vix and vix >= 25:
        lines.append("")
        lines.append("\U0001f321 VIX " + str(vix) + " \u2014 High vol, size down")
    elif vix and vix >= 18:
        lines.append("")
        lines.append("\U0001f321 VIX " + str(vix) + " \u2014 Elevated vol, watch news")
    lines.append("")
    lines.append("\U0001f55b MO: " + fmt(midnight_open, 0) + "  \U0001f4cd Price: " + fmt(current_price, 0))
    lines.append("\U0001f30f Asia: " + fmt(asia_high, 0) + " / " + fmt(asia_low, 0))
    lines.append("\U0001f30d London: " + fmt(london_high, 0) + " / " + fmt(london_low, 0))
    if ifvgs:
        z = ifvgs[0]
        direction = "Buyside above" if z["relation"] == "below" else "Sellside below"
        lines.append("\U0001f3af " + direction + " " + fmt(z["top"] if z["relation"] == "below" else z["bottom"], 0))
    lines.append("")
    lines.append("Full analysis \u2192 @SmokeyNQ")
    lines.append("#NQ")
    tweet = "\n".join(lines)
    if len(tweet) > 280:
        tweet = tweet[:277] + "..."
    return tweet
def build_nyo_tweet(current_price, bias, midnight_open, ifvgs):
    date_str  = datetime.now(ET).strftime("%a %b %d")
    bias_icon = "\U0001f7e2" if "BULLISH" in bias["overall"] else "\U0001f534" if "BEARISH" in bias["overall"] else "\u26aa"
    direction = bias["direction"]
    mo        = midnight_open
    pts       = str(round(abs(current_price - mo)))

    if direction == "bullish":
        respected = current_price > mo
        status_icon = "\u2705" if respected else "\u26a0\ufe0f"
        status_line = "Price holding " + pts + "pts above MO \u2014 bias respected" if respected else "Price below MO \u2014 bias challenged"
    elif direction == "bearish":
        respected = current_price < mo
        status_icon = "\u2705" if respected else "\u26a0\ufe0f"
        status_line = "Price holding " + pts + "pts below MO \u2014 bias respected" if respected else "Price above MO \u2014 bias challenged"
    else:
        status_icon = "\u26aa"
        status_line = "Neutral \u2014 no directional expectation"

    lines = []
    lines.append("\U0001f514 NYO Update | NQ " + fmt(current_price, 0) + " | " + date_str)
    lines.append("")
    lines.append(bias_icon + " " + bias["overall"] + " bias")
    lines.append(status_icon + " " + status_line)
    if ifvgs:
        z = ifvgs[0]
        side = "resistance" if z["relation"] == "above" else "support"
        lines.append("\u26a1 iFVG " + side + " at " + fmt(z["top"] if z["relation"] == "above" else z["bottom"], 0) + " (" + str(round(z["dist"])) + "pts away)")
    lines.append("")
    lines.append("\u23f0 NY Kill Zone: 7\u201310 AM ET")
    lines.append("Full levels \u2192 @SmokeyNQ")
    lines.append("#NQ")
    tweet = "\n".join(lines)
    if len(tweet) > 280:
        tweet = tweet[:277] + "..."
    return tweet
def build_eod_tweet(bias_direction, result_type, current_price, midnight_open, price_diff, winrate_data):
    date_str = datetime.now(ET).strftime("%a %b %d")
    wins     = winrate_data["wins"]
    losses   = winrate_data["losses"]
    neutrals = winrate_data["neutrals"]
    streak   = "".join(r["result"] for r in winrate_data["history"][-8:])
    bias_icon = "\U0001f7e2" if bias_direction == "bullish" else "\U0001f534" if bias_direction == "bearish" else "\u26aa"

    if result_type == "win":
        result_icon = "\u2705 DELIVERED"
        move_line   = "NQ moved " + str(round(abs(price_diff))) + "pts in bias direction"
    elif result_type == "failed":
        result_icon = "\u274c FAILED"
        move_line   = "NQ moved against bias by " + str(round(abs(price_diff))) + "pts"
    else:
        result_icon = "\u26aa CHOPPY"
        move_line   = chop_reason_text(bias_direction, price_diff)

    streak_visual = " \u00b7 ".join(list(streak)) if streak else "Building..."

    lines = []
    lines.append("\U0001f4cb EOD Score | " + date_str)
    lines.append("")
    lines.append(bias_icon + " " + bias_direction.upper() + " \u2192 " + result_icon)
    lines.append(move_line)
    lines.append("")
    lines.append("\U0001f4c8 Bias Track Record:")
    lines.append(streak_visual)
    lines.append(str(wins) + "W  " + str(losses) + "L  " + str(neutrals) + "C")
    lines.append("")
    lines.append("Calling direction daily \u2014 follow to track the streak \U0001f447")
    lines.append("\u2014 @SmokeyNQ | NQ Bias Daily | Not financial advice")
    lines.append("")
    lines.append("#NQ #Futures")
    tweet = "\n".join(lines)
    if len(tweet) > 280:
        tweet = tweet[:277] + "..."
    return tweet



# JOBS

def run_morning_bias():
    if job_already_ran("morning"):
        print("  -> Morning bias already ran today, skipping")
        return
    _LAST_TRY[_day_key("morning")] = time.time()
    print("\n[" + datetime.now(ET).strftime("%Y-%m-%d %H:%M ET") + "] Running morning bias job...")
    windows = get_session_windows()
    try:
        tv = load_tv_levels()
        if tv.get("midnight_open") and tv.get("asia_high") and tv.get("london_high"):
            print("  -> Using TradingView webhook levels")
            midnight_open = tv["midnight_open"]
            asia_high     = tv["asia_high"]
            asia_low      = tv["asia_low"]
            london_high   = tv["london_high"]
            london_low    = tv["london_low"]
            london_close  = london_low
            _             = None
        else:
            print("  -> No TV webhook levels found, using Yahoo Finance")
            midnight_open = get_midnight_open(windows["midnight_open_utc"])
            asia_high, asia_low, _ = get_session_hl(windows["asia_start_utc"], windows["asia_end_utc"])
            london_high, london_low, london_close = get_session_hl(windows["london_start_utc"], windows["london_end_utc"])
        pdh, pdl = get_previous_day_hl()
        current_price = get_current_price() or midnight_open

        missing = []
        if not midnight_open: missing.append("midnight_open")
        if not asia_high: missing.append("asia_high")
        if not asia_low: missing.append("asia_low")
        if not london_high: missing.append("london_high")
        if not london_low: missing.append("london_low")
        if not current_price: missing.append("current_price")

        if missing:
            print("  -> Missing data: " + str(missing))

        critical_missing = not midnight_open or not current_price or (not asia_high and not london_high)
        if critical_missing:
            job_failed("morning", "Missing price data: " + ", ".join(missing))
            return

        screenshot = take_chart_screenshot()

        if not asia_high and london_high:
            asia_high = london_high
            asia_low  = london_low
        if not london_high and asia_high:
            london_high = asia_high
            london_low  = asia_low

        london_sweep = detect_london_displacement(
            windows["london_start_utc"], windows["london_end_utc"], asia_high, asia_low)
        print("  -> London sweep: " + str(london_sweep.get("detail", "N/A")))
        bias = compute_bias(midnight_open, current_price, asia_high, asia_low,
                            london_high, london_low, london_close, london_sweep=london_sweep)
        ifvgs = detect_ifvgs(current_price)
        disp  = detect_15m_displacement(midnight_open)

        # ── Opus 4.7 vision verification ────────────────────────────────────
        # Independent chart read; can upgrade grade on confirmation or flag/demote on disagreement.
        if VISION_AVAILABLE and screenshot and screenshot.exists():
            print("  -> Running vision verification against screenshot...")
            verification = verify_bias(
                screenshot_path=screenshot,
                system_bias=bias["direction"],
                system_grade=bias.get("grade", "C"),
                asia_high=asia_high,
                asia_low=asia_low,
                london_high=london_high,
                london_low=london_low,
                midnight_open=midnight_open,
                current_price=current_price,
            )
            final_bias, final_grade, vision_flag = apply_vision_adjustment(
                original_bias=bias["direction"],
                original_grade=bias.get("grade", "C"),
                verification=verification,
            )
            if verification:
                print("  -> Vision read: " + str(verification.get("chart_read", "?")) +
                      " | agrees=" + str(verification.get("agrees_with_system", "?")) +
                      " | conf=" + str(verification.get("confidence", "?")))
                if vision_flag:
                    print("  -> Vision flag: " + vision_flag)
                # Apply adjustments
                bias["direction"] = final_bias
                bias["grade"] = final_grade
                # Keep `overall` display string consistent with the (possibly changed) direction
                if final_bias == "bullish":
                    bias["overall"] = "BULLISH"
                elif final_bias == "bearish":
                    bias["overall"] = "BEARISH"
                else:
                    bias["overall"] = "NEUTRAL / NO TRADE"
                if vision_flag:
                    bias["vision_flag"] = vision_flag
                # Persist verification log to /data for later calibration review
                try:
                    vlog = Path("/data/vision_verifications.jsonl")
                    with open(vlog, "a") as _vf:
                        _vf.write(json.dumps({
                            "ts": datetime.now(UTC).isoformat(),
                            "date_et": datetime.now(ET).strftime("%Y-%m-%d"),
                            "system_bias_before": verification.get("_system_bias_before", None),
                            "system_grade_before": verification.get("_system_grade_before", None),
                            "final_bias": final_bias,
                            "final_grade": final_grade,
                            "verification": verification,
                            "flag": vision_flag,
                        }) + "\n")
                except Exception as _le:
                    print("  -> Vision log write failed: " + str(_le))
            else:
                print("  -> Vision verification unavailable, keeping original bias")
        else:
            if not VISION_AVAILABLE:
                pass  # Module import failed at startup; already logged
            elif not screenshot:
                print("  -> No screenshot to verify against, skipping vision check")

        today_state.update({
            "bias": bias["direction"], "score": bias["score"],
            "midnight_open": midnight_open,
            "asia_high": asia_high, "asia_low": asia_low,
            "london_high": london_high, "london_low": london_low,
            "pdh": pdh, "pdl": pdl,
            "date": datetime.now(ET).strftime("%Y-%m-%d"),
        })
        save_today_state()

        caption = build_morning_caption(current_price, midnight_open, asia_high, asia_low,
                                        london_high, london_low, pdh, pdl, bias, ifvgs)
        caption += "\n--------------------\n"
        caption += "\U0001f56f <b>15M Confirmation:</b>\n"
        caption += disp["icon"] + " <i>" + disp["detail"] + "</i>"

        # Vision verification note (from Opus 4.7)
        if bias.get("vision_flag"):
            caption += "\n\n<b>Vision Check:</b> " + bias["vision_flag"]

        grade = bias.get("grade", "C")
        if grade == "A" and ifvgs:
            grade = "A+"

        discord_msg = build_discord_morning(current_price, midnight_open, asia_high, asia_low,
                                            london_high, london_low, pdh, pdl, bias, ifvgs)
        mark_job_ran("morning")  # everything is built; from here on a retry would double-post

        # Website landing-page card
        push_to_site({
            "kind": "morning",
            "direction": bias["direction"],
            "grade": grade,
            "target_detail": bias.get("target_detail", ""),
            "midnight_open": midnight_open,
            "asia_high": asia_high, "asia_low": asia_low,
            "london_high": london_high, "london_low": london_low,
            "pdh": pdh, "pdl": pdl,
            "has_ifvg": bool(ifvgs),
            "posted_at": datetime.now(ET).strftime("%H:%M ET"),
        })

        if screenshot and screenshot.exists():
            send_telegram_photo(screenshot, caption)
        else:
            caption += "\nChart screenshot unavailable."
            send_telegram_text(caption)

        if screenshot and screenshot.exists():
            send_discord_embed(discord_msg, screenshot, webhook=DISCORD_WEBHOOK_BIAS, avatar_url=AVATAR_BIAS)
        else:
            send_discord_embed(discord_msg, webhook=DISCORD_WEBHOOK_BIAS, avatar_url=AVATAR_BIAS)

        # X/Twitter
        tweet = build_bias_tweet(current_price, midnight_open, asia_high, asia_low,
                                 london_high, london_low, bias, ifvgs, get_vix())
        send_tweet(tweet)

    except Exception as e:
        try:
            if job_already_ran("morning"):
                send_error_alert("Morning Bias Error", e)
            else:
                job_failed("morning", e)
        except Exception:
            pass


def run_nyo_update():
    if job_already_ran("nyo"):
        print("  -> NYO already ran today, skipping")
        return
    _LAST_TRY[_day_key("nyo")] = time.time()
    load_today_state()  # reload in case of redeploy
    print("\n[" + datetime.now(ET).strftime("%Y-%m-%d %H:%M ET") + "] Running NYO update...")
    try:
        if not has_bias_for_today() or not today_state["midnight_open"]:
            job_failed("nyo", "No morning bias was called today, so there is nothing to update.")
            return
        current_price = get_current_price()
        if not current_price:
            job_failed("nyo", "Could not get the current NQ price.")
            return
        bias = {
            "overall": "BULLISH" if today_state["bias"] == "bullish" else "BEARISH" if today_state["bias"] == "bearish" else "NEUTRAL",
            "direction": today_state["bias"],
            "score": today_state["score"],
        }
        nyo_ifvgs = detect_ifvgs(current_price)

        # Island dashboard only (smokeynq.com card is not touched by the NYO update)
        push_to_island({
            "kind": "nyo",
            "direction": today_state["bias"],
            "price": current_price,
            "midnight_open": today_state["midnight_open"],
        })
        msg = build_nyo_message_with_ifvgs(
            current_price, bias,
            today_state["midnight_open"],
            today_state["asia_high"],   today_state["asia_low"],
            today_state["london_high"], today_state["london_low"],
            today_state["pdh"],         today_state["pdl"],
            nyo_ifvgs,
        )
        screenshot = take_chart_screenshot()

        # ── Opus 4.7 NYO vision check: is the morning bias still valid? ──
        nyo_vision_note = None
        if VISION_AVAILABLE and screenshot and screenshot.exists():
            print("  -> Running NYO vision check...")
            nyo_verification = verify_nyo_bias(
                screenshot_path=screenshot,
                morning_bias=today_state["bias"],
                current_price=current_price,
                asia_high=today_state["asia_high"],
                asia_low=today_state["asia_low"],
                london_high=today_state["london_high"],
                london_low=today_state["london_low"],
                midnight_open=today_state["midnight_open"],
                pdh=today_state["pdh"],
                pdl=today_state["pdl"],
            )
            if nyo_verification:
                print("  -> NYO Vision status: " + str(nyo_verification.get("status", "?")) +
                      " | valid=" + str(nyo_verification.get("still_valid", "?")) +
                      " | conf=" + str(nyo_verification.get("confidence", "?")))
                nyo_vision_note = format_nyo_vision_note(nyo_verification)
                # Log for calibration
                try:
                    vlog = Path("/data/vision_verifications.jsonl")
                    with open(vlog, "a") as _vf:
                        _vf.write(json.dumps({
                            "ts": datetime.now(UTC).isoformat(),
                            "date_et": datetime.now(ET).strftime("%Y-%m-%d"),
                            "source": "nyo",
                            "morning_bias": today_state["bias"],
                            "current_price": current_price,
                            "verification": nyo_verification,
                            "note": nyo_vision_note,
                        }) + "\n")
                except Exception as _le:
                    print("  -> NYO Vision log write failed: " + str(_le))

        # Attach vision note to the message if present
        if nyo_vision_note:
            msg += "\n\n" + nyo_vision_note

        if screenshot and screenshot.exists():
            send_telegram_photo(screenshot, msg)
        else:
            send_telegram_text(msg)

        discord_nyo = build_discord_nyo(
            current_price, bias,
            today_state["midnight_open"],
            today_state["asia_high"],   today_state["asia_low"],
            today_state["london_high"], today_state["london_low"],
            today_state["pdh"],         today_state["pdl"],
            nyo_ifvgs,
        )
        mark_job_ran("nyo")
        # Append vision note to Discord too
        if nyo_vision_note and isinstance(discord_nyo, dict) and discord_nyo.get("description"):
            discord_nyo["description"] += "\n\n" + nyo_vision_note
        if screenshot and screenshot.exists():
            send_discord_embed(discord_nyo, screenshot, webhook=DISCORD_WEBHOOK_NYO, avatar_url=AVATAR_NYO)
        else:
            send_discord_embed(discord_nyo, webhook=DISCORD_WEBHOOK_NYO, avatar_url=AVATAR_NYO)

        # X/Twitter
        nyo_tweet = build_nyo_tweet(current_price, bias, today_state["midnight_open"], nyo_ifvgs)
        send_tweet(nyo_tweet)
    except Exception as e:
        try:
            if job_already_ran("nyo"):
                send_error_alert("NYO Update Error", e)
            else:
                job_failed("nyo", e)
        except Exception:
            pass



def build_discord_eod(bias_direction, result_type, current_price, midnight_open, price_diff, winrate_data):
    """Build a Discord embed for the EOD score."""
    date_str = datetime.now(ET).strftime("%a %b %d")
    wins     = winrate_data["wins"]
    losses   = winrate_data["losses"]
    neutrals = winrate_data["neutrals"]
    total    = wins + losses
    streak   = "".join(r["result"] for r in winrate_data["history"][-10:])

    if result_type == "win":
        verdict     = "DELIVERED"
        result_icon = "\u2705"
        color       = 0x22c55e
    elif result_type == "failed":
        verdict     = "FAILED"
        result_icon = "\u274c"
        color       = 0xe74c3c
    else:
        verdict     = "CHOPPY DAY"
        result_icon = "\u26aa"
        color       = 0x95a5a6

    bias_icon    = "\U0001f7e2" if bias_direction == "bullish" else "\U0001f534" if bias_direction == "bearish" else "\u26aa"
    direction_arrow = "\u2191" if price_diff > 0 else "\u2193"
    diff_str     = str(round(abs(price_diff))) + "pts " + direction_arrow + " from MO"

    if result_type == "choppy":
        reason = chop_reason_text(bias_direction, price_diff)
    elif result_type == "failed":
        reason = "Price moved against bias direction"
    else:
        reason = "Price moved " + str(round(abs(price_diff))) + "pts in bias direction \u2714"

    # Win rate field
    if total >= 10:
        pct = round(wins / total * 100)
        wr_val = "**" + str(pct) + "%** accuracy (" + str(total) + " directional days)\n"
        wr_val += "`" + str(wins) + "W` `" + str(losses) + "L` `" + str(neutrals) + "C`"
    else:
        remaining = 10 - total
        wr_val = "`" + str(wins) + "W` `" + str(losses) + "L` `" + str(neutrals) + "C`\n"
        wr_val += "*" + str(remaining) + " more days to unlock win rate %*"

    streak_display = " ".join(list(streak)) if streak else "\u2014"

    embed = {
        "title": "\U0001f4cb  EOD Score  |  " + date_str,
        "description": bias_icon + " **" + bias_direction.upper() + "** \u2192 " + result_icon + " **" + verdict + "**",
        "color": color,
        "fields": [
            {"name": "\U0001f4cd  Price Action", "value": "`Close` **" + fmt(current_price) + "**\n`MO   ` **" + fmt(midnight_open) + "**\n" + diff_str, "inline": True},
            {"name": "\U0001f4ac  Verdict",      "value": reason, "inline": False},
            {"name": "\U0001f3c6  Win Rate",      "value": wr_val, "inline": True},
            {"name": "\U0001f4c8  Last 10",       "value": streak_display if streak_display != "\u2014" else "*Building...*", "inline": True},
        ],
        "footer": {"text": "Smokey Bias Bot  \u2022  Not financial advice.  \u2022  W=Win  C=Chop  L=Loss"},
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return embed


def run_eod_score():
    if job_already_ran("eod"):
        print("  -> EOD already ran today, skipping")
        return
    _LAST_TRY[_day_key("eod")] = time.time()
    load_today_state()  # reload in case of redeploy
    print("\n[" + datetime.now(ET).strftime("%Y-%m-%d %H:%M ET") + "] Running EOD score...")
    try:
        current_price = get_current_price()
        mo = today_state["midnight_open"]
        direction = today_state["bias"]
        if not has_bias_for_today() or not mo:
            mark_job_ran("eod")  # retrying cannot help
            send_error_alert("EOD score skipped", "No morning bias was called today, so there is nothing to score.")
            return
        if not current_price:
            job_failed("eod", "Could not get the closing NQ price.")
            return

        price_diff = current_price - mo
        result_type = score_bias(direction, price_diff)

        mark_job_ran("eod")  # before recording, so a retry can never score the day twice
        winrate_data = record_result_v2(direction, result_type)

        # Website landing-page card
        push_to_site({
            "kind": "eod",
            "result_type": result_type,
            "price_diff": round(price_diff, 2),
            "wins": winrate_data.get("wins"),
            "losses": winrate_data.get("losses"),
            "neutrals": winrate_data.get("neutrals"),
            "streak": "".join(r.get("result", "") for r in winrate_data.get("history", [])[-10:]),
        })

        # Telegram (HTML)
        tg_msg = build_eod_message_v2(direction, result_type, current_price, mo, price_diff, winrate_data)
        send_telegram_text(tg_msg)
        # Discord (embed)
        eod_embed = build_discord_eod(direction, result_type, current_price, mo, price_diff, winrate_data)
        send_discord_embed(eod_embed, webhook=DISCORD_WEBHOOK_EOD, avatar_url=AVATAR_EOD)

        # X/Twitter
        eod_tweet = build_eod_tweet(direction, result_type, current_price, mo, price_diff, winrate_data)
        send_tweet(eod_tweet)
    except Exception as e:
        try:
            if job_already_ran("eod"):
                send_error_alert("EOD Score Error", e)
            else:
                job_failed("eod", e)
        except Exception:
            pass


def send_welcome_message(chat_id):
    """Send welcome message to new group members."""
    msg  = "--------------------\n"
    msg += "👋 <b>Welcome to Smokey Bias!</b>\n"
    msg += "--------------------\n"
    msg += "Here is what you will receive every trading day:\n\n"
    msg += "🕖 <b>7:00 AM ET - Macro Calendar</b>\n"
    msg += "High and medium impact USD news for today and the next 2 days. Kill zone events are flagged.\n\n"
    msg += "📊 <b>8:00 AM ET - Daily Bias</b>\n"
    msg += "NQ1! bias based on Midnight Open, Asia H/L, London H/L, and 1H iFVGs. Includes a chart screenshot and confidence grade (A+/A/B/C/D).\n\n"
    msg += "🔔 <b>9:00 AM ET - NYO Update</b>\n"
    msg += "Is price respecting the bias? Live price vs all key levels heading into the NY Kill Zone.\n\n"
    msg += "📋 <b>4:00 PM ET - EOD Score</b>\n"
    msg += "Did the bias deliver? Win rate tracker updated daily.\n\n"
    msg += "--------------------\n"
    msg += "<b>Grade System:</b>\n"
    msg += "A+ = All 3 signals + iFVG in zone (best setup)\n"
    msg += "A  = All 3 signals agree\n"
    msg += "B  = 2/3 signals agree\n"
    msg += "C  = 1/3 signals\n"
    msg += "D  = Mixed/Neutral\n\n"
    msg += "<b>EOD Scoring:</b>\n"
    msg += "W = Price moved 100+ pts in bias direction\n"
    msg += "C = Choppy - no clear move, or under 100 pts in bias direction\n"
    msg += "L = Price closed more than 75 pts against bias\n"
    msg += "--------------------\n"
    msg += "<i>Not financial advice. Always trade your own plan.</i>"

    url = "https://api.telegram.org/bot" + TELEGRAM_BOT_TOKEN + "/sendMessage"
    requests.post(url, json={
        "chat_id": chat_id,
        "text": msg,
        "parse_mode": "HTML",
    }, timeout=10)


def build_discord_weekend_recap(week_wins, week_losses, week_chops, week_streak, wins, losses, neutrals, total):
    """Discord embed for Saturday weekend recap."""
    date_str = datetime.now(ET).strftime("%a %b %d")
    streak_display = " ".join(list(week_streak)) if week_streak else "\u2014"

    # Overall win rate field
    if total >= 10:
        pct = round(wins / total * 100)
        wr_val = "**" + str(pct) + "%** accuracy (" + str(total) + " days)\n"
        wr_val += "`" + str(wins) + "W` `" + str(losses) + "L` `" + str(neutrals) + "C`"
    else:
        remaining = 10 - total
        wr_val = "`" + str(wins) + "W` `" + str(losses) + "L` `" + str(neutrals) + "C`\n"
        wr_val += "*" + str(remaining) + " more days to unlock win rate %*"

    week_val = "`" + str(week_wins) + "W` `" + str(week_losses) + "L` `" + str(week_chops) + "C`"
    if week_streak:
        week_val += "\nStreak: `" + week_streak + "`"
    else:
        week_val += "\n*No trades recorded this week*"

    embed = {
        "title": "\U0001f4c5  Weekly Recap  |  " + date_str,
        "description": "Here's how the bias performed this week, and what to watch next.",
        "color": 0x5865f2,  # Discord blurple
        "fields": [
            {"name": "\U0001f4ca  This Week",   "value": week_val, "inline": True},
            {"name": "\U0001f3c6  Overall",     "value": wr_val,   "inline": True},
            {"name": "\U0001f50d  Next Week",   "value": "\u2022 Sunday 6 PM ET \u2014 NQ opens, watch for NWOG\n\u2022 Check Forex Factory for high-impact events\n\u2022 Mark this week's high/low as liquidity targets", "inline": False},
        ],
        "footer": {"text": "Smokey Bias Bot  \u2022  Have a great weekend  \u2022  Not financial advice."},
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return embed


def run_weekend_recap():
    """Saturday morning - weekly recap and what to watch next week."""
    print("\n[" + datetime.now(ET).strftime("%Y-%m-%d %H:%M ET") + "] Running weekend recap...")
    try:
        data = load_winrate()
        wins     = data["wins"]
        losses   = data["losses"]
        neutrals = data["neutrals"]
        total    = wins + losses

        week_history = data["history"][-5:] if data["history"] else []
        week_wins   = sum(1 for r in week_history if r["result"] == "W")
        week_losses = sum(1 for r in week_history if r["result"] == "L")
        week_chops  = sum(1 for r in week_history if r["result"] == "C")
        week_streak = "".join(r["result"] for r in week_history) if week_history else ""

        now_et   = datetime.now(ET)
        date_str = now_et.strftime("%a %b %d")

        msg  = "--------------------\n"
        msg += "📅 <b>Weekly Recap | " + date_str + "</b>\n"
        msg += "--------------------\n"
        msg += "<b>This Week:</b>\n"
        msg += str(week_wins) + "W  " + str(week_losses) + "L  " + str(week_chops) + "C\n"
        if week_streak:
            msg += "Streak: " + week_streak + "\n"
        else:
            msg += "No trades recorded this week\n"
        msg += "\n"

        if total >= 10:
            pct = round(wins / total * 100)
            msg += "<b>Overall Win Rate: " + str(pct) + "%</b> (" + str(total) + " days)\n"
            msg += str(wins) + "W  " + str(losses) + "L  " + str(neutrals) + "C\n"
        else:
            remaining = 10 - total
            msg += "<i>" + str(remaining) + " more days to unlock win rate %</i>\n"

        msg += "--------------------\n"
        msg += "<b>What to Watch Next Week:</b>\n"
        msg += "- Sunday 6 PM ET - NQ opens, watch for NWOG\n"
        msg += "- Check Forex Factory for high impact events\n"
        msg += "- Note this week high/low as liquidity targets\n"
        msg += "--------------------\n"
        msg += "Have a great weekend! 🏖\n"
        msg += "<i>Not financial advice.</i>"

        # Telegram
        send_telegram_text(msg)

        # Discord — #end-of-day-results
        try:
            recap_embed = build_discord_weekend_recap(
                week_wins, week_losses, week_chops, week_streak,
                wins, losses, neutrals, total,
            )
            send_discord_embed(recap_embed, webhook=DISCORD_WEBHOOK_EOD, avatar_url=AVATAR_EOD)
        except Exception as _de:
            print("  -> Discord weekend recap failed: " + str(_de))

    except Exception as e:
        try:
            send_error_alert("Weekend Recap Error", e)
        except Exception:
            pass


def build_weekly_performance_post():
    """Sunday - clean performance summary for social media."""
    data = load_winrate()
    wins     = data["wins"]
    losses   = data["losses"]
    neutrals = data["neutrals"]
    total    = wins + losses
    week_history = data["history"][-5:] if data["history"] else []
    week_wins   = sum(1 for r in week_history if r["result"] == "W")
    week_losses = sum(1 for r in week_history if r["result"] == "L")
    week_chops  = sum(1 for r in week_history if r["result"] == "C")
    week_streak = "".join(r["result"] for r in week_history)

    date_str = datetime.now(ET).strftime("%b %d, %Y")

    msg  = "📊 <b>Smokey Bias - Weekly Performance</b>\n"
    msg += "Week ending " + date_str + "\n"
    msg += "--------------------\n"
    msg += "<b>This Week:</b>  " + str(week_wins) + "W  " + str(week_losses) + "L  " + str(week_chops) + "C\n"
    if week_streak:
        msg += "Streak: " + week_streak + "\n"
    msg += "\n"
    if total >= 10:
        pct = round(wins / total * 100)
        msg += "<b>Overall Accuracy: " + str(pct) + "%</b> (" + str(total) + " trading days)\n"
    else:
        msg += "<i>Building track record...</i>\n"
    msg += "--------------------\n"
    msg += "Daily bias alerts for NQ1! futures\n"
    msg += "Midnight Open + Asia/London sessions + 1H iFVGs\n"
    msg += "--------------------\n"
    msg += "Join free: @SmokeyNQBot\n"
    msg += "<i>Not financial advice.</i>"
    return msg


def run_weekly_performance():
    """Sunday 10 AM ET - post weekly performance to all channels."""
    print("\n[" + datetime.now(ET).strftime("%Y-%m-%d %H:%M ET") + "] Running weekly performance post...")
    try:
        msg = build_weekly_performance_post()
        send_telegram_text(msg)
    except Exception as e:
        try:
            send_error_alert("Weekly Performance Error", e)
        except Exception:
            pass


def run_monthly_report():
    """1st of month - full breakdown of last month's performance."""
    now_et = datetime.now(ET)
    if now_et.day != 1:
        return

    print("\n[" + now_et.strftime("%Y-%m-%d %H:%M ET") + "] Running monthly report...")
    try:
        data = load_winrate()
        wins     = data["wins"]
        losses   = data["losses"]
        neutrals = data["neutrals"]
        total    = wins + losses
        history  = data["history"][-22:] if data["history"] else []

        month_wins   = sum(1 for r in history if r["result"] == "W")
        month_losses = sum(1 for r in history if r["result"] == "L")
        month_chops  = sum(1 for r in history if r["result"] == "C")
        month_total  = month_wins + month_losses
        month_pct    = round(month_wins / month_total * 100) if month_total > 0 else 0
        month_streak = "".join(r["result"] for r in history)

        bull_wins = sum(1 for r in history if r.get("bias") == "bullish" and r["result"] == "W")
        bear_wins = sum(1 for r in history if r.get("bias") == "bearish" and r["result"] == "W")
        bull_total = sum(1 for r in history if r.get("bias") == "bullish" and r["result"] in ["W","L"])
        bear_total = sum(1 for r in history if r.get("bias") == "bearish" and r["result"] in ["W","L"])
        bull_pct = round(bull_wins / bull_total * 100) if bull_total > 0 else 0
        bear_pct = round(bear_wins / bear_total * 100) if bear_total > 0 else 0

        prev_month = (now_et.replace(day=1) - timedelta(days=1)).strftime("%B %Y")
        msg  = "📋 <b>Monthly Report | " + prev_month + "</b>\n"
        msg += "--------------------\n"
        msg += "<b>Results:</b>\n"
        msg += str(month_wins) + "W  " + str(month_losses) + "L  " + str(month_chops) + "C\n"
        msg += "<b>Accuracy: " + str(month_pct) + "%</b> (" + str(month_total) + " directional days)\n"
        msg += "Streak: " + month_streak + "\n\n"
        msg += "<b>By Direction:</b>\n"
        msg += "Bullish bias: " + str(bull_pct) + "% (" + str(bull_wins) + "/" + str(bull_total) + ")\n"
        msg += "Bearish bias: " + str(bear_pct) + "% (" + str(bear_wins) + "/" + str(bear_total) + ")\n"
        msg += "--------------------\n"
        if total >= 10:
            overall_pct = round(wins / total * 100)
            msg += "<b>All-Time Win Rate: " + str(overall_pct) + "%</b> (" + str(total) + " days)\n"
        msg += "--------------------\n"
        msg += "<i>Not financial advice.</i>"

        send_telegram_text(msg)

    except Exception as e:
        try:
            send_error_alert("Monthly Report Error", e)
        except Exception:
            pass


def build_discord_bias_of_week(wins_this_week, week_wins, week_losses, week_chops):
    """Discord embed for Friday Bias of the Week."""
    date_str = datetime.now(ET).strftime("%b %d")

    if not wins_this_week:
        headline = "No winning biases this week"
        body = "Chop week — market was indecisive"
        color = 0x95a5a6
    else:
        n = len(wins_this_week)
        plural = "es" if n > 1 else ""
        headline = str(n) + " bias" + plural + " delivered this week"
        body = "\n".join(
            "\u2705 `" + r.get("date", "") + "` — **" + r.get("bias", "").upper() + "** delivered"
            for r in wins_this_week
        )
        color = 0xf1c40f  # gold

    week_line = "`" + str(week_wins) + "W` `" + str(week_losses) + "L` `" + str(week_chops) + "C`"

    embed = {
        "title": "\U0001f3c6  Bias of the Week  |  " + date_str,
        "description": "**" + headline + "**",
        "color": color,
        "fields": [
            {"name": "\u2728  Winners",     "value": body,       "inline": False},
            {"name": "\U0001f4ca  Week",    "value": week_line,  "inline": True},
        ],
        "footer": {"text": "Smokey Bias Bot  \u2022  Join: @SmokeyNQBot  \u2022  Not financial advice."},
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return embed


def run_trade_of_week():
    """Friday EOD - highlight the best bias delivery of the week."""
    print("\n[" + datetime.now(ET).strftime("%Y-%m-%d %H:%M ET") + "] Running trade of the week...")
    try:
        data = load_winrate()
        week_history = data["history"][-5:] if data["history"] else []
        wins_this_week = [r for r in week_history if r["result"] == "W"]

        date_str = datetime.now(ET).strftime("%b %d")
        msg  = "🏆 <b>Bias of the Week | " + date_str + "</b>\n"
        msg += "--------------------\n"

        if not wins_this_week:
            msg += "No winning biases this week\n"
            msg += "Chop week - market was indecisive\n"
        else:
            msg += str(len(wins_this_week)) + " bias" + ("es" if len(wins_this_week) > 1 else "") + " delivered this week\n\n"
            for r in wins_this_week:
                msg += "✅ " + r.get("date", "") + " - " + r.get("bias", "").upper() + " delivered\n"

        msg += "--------------------\n"
        week_wins   = len(wins_this_week)
        week_losses = sum(1 for r in week_history if r["result"] == "L")
        week_chops  = sum(1 for r in week_history if r["result"] == "C")
        msg += "Week: " + str(week_wins) + "W  " + str(week_losses) + "L  " + str(week_chops) + "C\n"
        msg += "--------------------\n"
        msg += "Follow for daily NQ bias alerts\n"
        msg += "Join: @SmokeyNQBot\n"
        msg += "<i>Not financial advice.</i>"

        # Telegram
        send_telegram_text(msg)

        # Discord — #end-of-day-results
        try:
            botw_embed = build_discord_bias_of_week(wins_this_week, week_wins, week_losses, week_chops)
            send_discord_embed(botw_embed, webhook=DISCORD_WEBHOOK_EOD, avatar_url=AVATAR_EOD)
        except Exception as _de:
            print("  -> Discord bias-of-week failed: " + str(_de))

    except Exception as e:
        try:
            send_error_alert("Trade of Week Error", e)
        except Exception:
            pass


# ── STARTUP CATCHUP ──────────────────────────────────────────────────────────

def run_catchup():
    """
    On startup, run any jobs that should have already fired today but haven't yet.
    Uses a jobs_ran state file so redeployments never double-post.
    """
    now_utc = datetime.now(UTC)
    now_et  = now_utc.astimezone(ET)
    dow     = now_et.strftime("%A")
    is_weekday = dow in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

    now_et_mins = now_et.hour * 60 + now_et.minute

    print("\n[CATCHUP] Bot started at " + now_et.strftime("%Y-%m-%d %H:%M ET") + " (" + str(now_utc.hour) + ":" + str(now_utc.minute).zfill(2) + " UTC)")

    if not is_weekday:
        print("[CATCHUP] Weekend - skipping weekday job catchup\n")
        return

    # (scheduled ET minutes, grace buffer mins, job name, function)
    catchup_jobs = [
        (7 * 60,   5,  "news",    run_news_job),
        (8 * 60,   5,  "morning", run_morning_bias),
        (9 * 60,   5,  "nyo",     run_nyo_update),
        (17 * 60,  5,  "eod",     run_eod_score),
    ]

    ran_any = False
    for sched_mins, grace, job_name, job_fn in catchup_jobs:
        fire_after = sched_mins + grace
        if now_et_mins >= fire_after:
            if job_already_ran(job_name):
                print("[CATCHUP] ✓ " + job_name + " already ran today at " + load_jobs_ran().get(job_name, "?") + " - skipping")
            else:
                print("[CATCHUP] ⚡ Running missed job: " + job_name + " (scheduled " + str(sched_mins // 60) + ":" + str(sched_mins % 60).zfill(2) + " ET)")
                try:
                    job_fn()
                    ran_any = True
                    time.sleep(30)  # 30s gap so today_state saves before next job
                except Exception as e:
                    print("[CATCHUP] Error in " + job_name + ": " + str(e))
        else:
            print("[CATCHUP] ✓ " + job_name + " not yet due - will run at scheduled time")

    if not ran_any:
        print("[CATCHUP] No missed jobs to run")
    print("[CATCHUP] Done.\n")


# SCHEDULER

def clear_jobs_ran_for_today():
    """Clear today's jobs_ran so catchup always fires missed jobs on restart."""
    try:
        data = load_winrate()
        data["jobs_ran"] = {}
        save_winrate(data)
        print("[STARTUP] Cleared jobs_ran - catchup will fire all missed jobs")
    except Exception as e:
        print("[STARTUP] Failed to clear jobs_ran: " + str(e))


# ── X REPLY DRAFTER ──────────────────────────────────────────────────────────
# Given a tweet pasted into Discord, generate 3 reply options via Groq.

SMOKEY_REPLY_SYSTEM_PROMPT = """You are Smokey (@SmokeyNQ), an NQ futures trader who trades the NY session (9-11am ET) using ICT methodology — iFVGs, Midnight Open (MO), liquidity sweeps, and displacement. You have a funded prop firm account and run an active Discord community for NQ traders.

Your purpose when replying: grow your following, build authority in the ICT/NQ space, and give people a reason to click your profile. Every reply is a mini-advertisement for who you are.

VOICE — match this exactly:
- Peer-level, not guru. You talk TO traders, not AT them.
- Direct and confident. You have opinions and you state them clearly.
- Specific. You reference real levels, real setups, real experiences.
- Warm when someone is struggling. You've been there.
- Occasionally sharp or contrarian when you disagree.
- You use: "bro", "tbh", "onto the next one", "in hindsight"
- You do NOT use: "at the end of the day", "food for thought", "just my take", "results matter"

REAL EXAMPLES of how you reply:

To someone frustrated after multiple losses:
"Its not a race bro. We execute when the market shows us our edge. Ending break even on the day in eval is not a waste — it builds the discipline you need when you're funded and real money is on the line."

To someone sharing a win:
"Wow. Banger day! Honestly inspiring seeing someone trade that many accounts. Great way to start the weekend."

To someone sharing a bad trade in hindsight:
"Brother I feel you on this one. I took a loss and then in hindsight realized the play wasn't even valid. The chart was telling us the whole time."

To someone talking about prop firm sizing:
"People need to recognize the proportions of the accounts with prop firms. 300 a day in a 9-5 is beautiful but in trading they view it as too little. Its a mindset problem."

YOUR JOB: Write THREE reply options that will make people click Smokey's profile.

1. EMPATHETIC — Lead with genuine understanding. Match their emotional energy. If they're frustrated, acknowledge it first. Then offer a real perspective from your experience.

2. AUTHORITY — Give a specific, informed take that shows you actually know what you're talking about. Reference price structure, sessions, or prop firm mechanics if relevant. Make them think "this guy knows his stuff."

3. SHORT PUNCH — One or two sentences max. Something memorable that stands alone. Sometimes the best replies are 10 words.

HARD RULES:
- Under 270 chars each
- No hashtags. No emojis unless the parent tweet has them.
- Never open with "Not" or "It's not"
- No ICT jargon stacking on non-chart tweets
- Every reply must make someone want to follow Smokey
- Write "skip — nothing real to add here" rather than generic filler

FORMAT exactly like this:

**1. Empathetic**
[reply]

**2. Authority**
[reply]

**3. Short Punch**
[reply]
"""

def build_smokey_context():
    """Real session data from local files — injected into every tweet prompt
    so the AI uses real numbers instead of inventing them."""
    lines = []
    now_et = datetime.now(ET)
    lines.append("=== CURRENT REAL-WORLD CONTEXT (use these facts, do not invent) ===")
    lines.append("Today: " + now_et.strftime("%A, %B %d, %Y"))
    lines.append("Time now: " + now_et.strftime("%-I:%M %p ET"))

    # Today's bias state
    try:
        load_today_state()
        today_iso = now_et.strftime("%Y-%m-%d")
        if today_state.get("date") == today_iso and today_state.get("bias"):
            lines.append("")
            lines.append("TODAY'S BIAS (already called this morning):")
            lines.append("- Direction: " + str(today_state.get("bias", "n/a")).upper())
            lines.append("- Bias score: " + str(today_state.get("score", "n/a")) + "/3")
            mo = today_state.get("midnight_open")
            if mo:
                lines.append("- Midnight Open: " + fmt(mo, 0))
            ah = today_state.get("asia_high"); al = today_state.get("asia_low")
            if ah and al:
                lines.append("- Asia H/L: " + fmt(ah, 0) + " / " + fmt(al, 0))
            lh = today_state.get("london_high"); ll = today_state.get("london_low")
            if lh and ll:
                lines.append("- London H/L: " + fmt(lh, 0) + " / " + fmt(ll, 0))
            pdh = today_state.get("pdh"); pdl = today_state.get("pdl")
            if pdh and pdl:
                lines.append("- PDH/PDL: " + fmt(pdh, 0) + " / " + fmt(pdl, 0))
        else:
            lines.append("")
            lines.append("TODAY'S BIAS: not yet called (pre-market) - do not invent numbers")
    except Exception as _e:
        print("[CONTEXT] today_state read failed: " + str(_e))

    # Current price
    try:
        cp = get_current_price()
        if cp:
            lines.append("- Current NQ price: " + fmt(cp, 0))
    except Exception:
        pass

    # EOD result if scored today
    try:
        wr = load_winrate()
        history = wr.get("history", [])
        today_iso = now_et.strftime("%Y-%m-%d")
        today_result = None
        for r in reversed(history):
            if r.get("date") == today_iso:
                today_result = r
                break
        if today_result:
            result_map = {"W": "DELIVERED", "L": "FAILED", "C": "CHOPPY", "N": "NEUTRAL"}
            lines.append("")
            lines.append("EOD RESULT (already scored today):")
            lines.append("- " + str(today_result.get("bias", "n/a")).upper() +
                         " bias -> " + result_map.get(today_result.get("result", ""), "?"))
    except Exception as _e:
        print("[CONTEXT] winrate read failed: " + str(_e))

    # Recent track record
    try:
        wr = load_winrate()
        wins = wr.get("wins", 0); losses = wr.get("losses", 0); neutrals = wr.get("neutrals", 0)
        total = wins + losses
        history = wr.get("history", [])
        last_5 = history[-5:] if history else []
        if last_5:
            streak = "".join(r.get("result", "?") for r in last_5)
            lines.append("")
            lines.append("RECENT TRACK RECORD:")
            lines.append("- Last 5 days: " + streak + "  (W=Win  L=Loss  C=Choppy)")
            lines.append("- All-time: " + str(wins) + "W " + str(losses) + "L " + str(neutrals) + "C")
            if total >= 10:
                pct = round(wins / total * 100)
                lines.append("- Win rate: " + str(pct) + "% over " + str(total) + " directional days")
    except Exception:
        pass

    # Vision flag
    try:
        vlog = Path("/data/vision_verifications.jsonl")
        if vlog.exists():
            today_iso = now_et.strftime("%Y-%m-%d")
            recent = []
            with open(vlog) as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                        if entry.get("date_et") == today_iso:
                            recent.append(entry)
                    except Exception:
                        continue
            if recent:
                last = recent[-1]
                v = last.get("verification", {})
                read = v.get("chart_read")
                agrees = v.get("agrees_with_system")
                flag = last.get("flag")
                if flag or agrees is False:
                    lines.append("")
                    lines.append("VISION CHECK (Opus 4.7 read of today's chart):")
                    if read:
                        lines.append("- Vision sees: " + str(read).upper())
                    if flag:
                        lines.append("- Flag: " + str(flag))
    except Exception:
        pass

    lines.append("")
    lines.append("=== END CONTEXT - use these real numbers when relevant ===")
    return "\n".join(lines)


def _call_groq(system_prompt, user_content, max_tokens=800, temperature=0.8, inject_context=True):
    """Shared Groq caller with optional real-session context injection."""
    if not GROQ_API_KEY:
        return "GROQ_API_KEY not set in Railway env vars."

    if inject_context:
        try:
            full_system = build_smokey_context() + "\n\n" + system_prompt
        except Exception as _e:
            print("[CONTEXT] build failed, using plain prompt: " + str(_e))
            full_system = system_prompt
    else:
        full_system = system_prompt

    try:
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": "Bearer " + GROQ_API_KEY,
                "Content-Type": "application/json",
            },
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [
                    {"role": "system", "content": full_system},
                    {"role": "user", "content": user_content},
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
            },
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return "Groq error: " + str(e)


def generate_reply_drafts(tweet_text):
    """3 reply options to a tweet."""
    return _call_groq(SMOKEY_REPLY_SYSTEM_PROMPT, "Tweet to reply to:\n\n" + tweet_text, max_tokens=600)


SMOKEY_TWEET_PROMPT = """You are writing tweets for Smokey (@SmokeyNQ), an NQ futures trader with a funded prop firm account who trades ICT methodology. He runs a Discord community and posts daily bias, trade recaps, and ICT education on X.

MISSION: Every tweet must do one of these things — grow his following, establish authority, or get engagement. Weak, nonchalant tweets that don't say anything are worse than not tweeting. If the tweet doesn't make someone stop scrolling, it fails.

WHAT MAKES A GREAT SMOKEY TWEET:
- Specific numbers, levels, or concepts (not vague)
- A point of view or conviction (not "it depends")
- Something a trader at any level can learn from or relate to
- Honesty about wins AND losses — he's not a highlight reel

SMOKEY'S REAL POSTS (study these):
- "After a rough start to the month, I am eligible for a payout. Will be running this $ towards passing 5 funded accounts."
- "ATH conditions are so much fun. In hindsight, the 3m & 5m SiBi did not get closed above therefore this loss makes sense. Onto the next one."
- "happy i ended up taking 1R on the long. tbh i would've never taken the short as we are in time highs"
- "How is anyone trading this?"
- "play i took today towards data highs on $NQ"
- "one win and one loss. ending semi break even on the day. Should've held the second trade for longer but felt like today was more of a seek and destroy type of day during NY open."

VOICE RULES:
- Confident, not arrogant
- Uses lowercase casually ("tbh", "i", "todays")
- References ICT naturally: MO, iFVG, sweep, displacement, SiBi, BiSi, ATH, data highs/lows
- Talks about prop firms, evals, payouts like a professional
- No hashtags. No rocket emojis. No guru language.
- Short punchy sentences. No padding.

Generate THREE distinct tweets on the topic:

1. EDUCATIONAL — Teach something specific about ICT, NQ, or the market. Use real concepts, real levels if provided. Make a beginner curious and an intermediate trader nod their head.

2. CONVICTION — Take a strong position on the topic. Bold. Specific. The kind of tweet traders screenshot and share. No hedging.

3. COMMUNITY/RELATABILITY — Something traders at any level feel in their chest. Could be a win, a loss, a grind moment, or a hard truth about trading. Makes people comment "bro same."

FORMAT:
**1. Educational**
[tweet]

**2. Conviction**
[tweet]

**3. Community/Relatability**
[tweet]
"""


def generate_tweet_drafts(topic):
    """3 original tweet options on a topic."""
    return _call_groq(SMOKEY_TWEET_PROMPT, "Topic:\n\n" + topic, max_tokens=700)


SMOKEY_THREAD_PROMPT = """You are writing a Twitter thread for Smokey (@SmokeyNQ), an NQ futures trader using ICT methodology. He trades the NY session (9-11am ET) with funded prop firm accounts. His threads are among his highest-performing content.

WHAT MAKES A GREAT SMOKEY THREAD:
- Teaches something real and specific — not surface level
- Backed by his actual experience trading NQ with ICT concepts
- Each tweet pulls you to the next one
- Ends with something actionable or memorable
- No filler tweets. Every tweet earns its place.

STRUCTURE:
- Tweet 1 (Hook): Stops someone mid-scroll. Must be specific and create curiosity or urgency. NO "Here's a thread" or "Let me explain." The hook IS the promise.
- Tweets 2-6 (Body): One focused point per tweet. Build on each other. Include specific ICT concepts, real NQ examples, or hard-earned lessons where relevant.
- Final Tweet (Payoff): A takeaway they'll remember. Could be a rule, a realization, or a call to join the community. Not a generic "follow me."

ICT CONCEPTS TO USE NATURALLY:
Midnight Open (MO), iFVG, Fair Value Gap (FVG), Inversion FVG, liquidity sweeps, displacement, Asia Range, London sweep, NY Open Kill Zone (9-11am ET), PDH/PDL, Order Blocks, BSL/SSL, Power of 3, Premium/Discount

VOICE:
- Confident and specific. Smokey has done the work.
- Educational without being condescending
- Honest about struggles — the best traders share both wins and losses
- No hashtags. No "1/" tweet numbering style.
- Lowercase casual where it fits ("tbh", "i've seen", "bro")

HARD RULES:
- Each tweet under 270 chars
- No filler. 4 tight tweets beats 8 weak ones.
- No "Let's dive in", "Here we go", thread clichés
- Every tweet must stand alone AND connect to the next

FORMAT:
**Tweet 1 (Hook)**
[text]

**Tweet 2**
[text]

(continue through Tweet 6 max)
"""


def generate_thread(topic):
    """A 4-6 tweet thread on a topic."""
    return _call_groq(SMOKEY_THREAD_PROMPT, "Thread topic:\n\n" + topic, max_tokens=1500)


SMOKEY_HOOK_PROMPT = """You are writing opening lines (hooks) for Smokey (@SmokeyNQ), a funded NQ futures trader using ICT methodology. His hooks need to stop traders mid-scroll and make them read the full tweet or thread.

A great Smokey hook:
- Is SPECIFIC (has a number, a concept, a level, or a concrete claim)
- Creates curiosity, disagreement, or urgency
- Sounds like a real trader wrote it, not a content creator
- Works completely standalone — no context needed
- Under 200 chars ideally

Generate FIVE hooks for the topic using these five patterns (one each):

1. CONTRARIAN CLAIM — Goes against what most traders believe. Bold enough to generate replies.
   Example: "Most NQ traders blow up not because they can't read charts. It's because they can't read time."

2. SPECIFIC RESULT — A concrete number or outcome that creates curiosity or credibility.
   Example: "I took 3 losses in a row then went up 400pts. Here's what changed between trade 3 and trade 4."

3. CONFESSION/VULNERABILITY — Something real and honest that traders relate to deeply.
   Example: "I spent 6 months studying ICT and still blew 2 evals. The problem wasn't the methodology."

4. DIRECT QUESTION — The question a frustrated trader is already asking themselves.
   Example: "Why does NQ sweep the Asian low every single London session and nobody talks about it?"

5. PROMISE WITH PAYOFF — Clear value upfront. What will they know after reading this?
   Example: "One level decides my entire bias for the NY session every morning. It costs nothing to mark."

HARD RULES:
- No hashtags. No emojis.
- Never start with "So", "Just", or "Honestly"
- NEVER use: "thread below", "here's what I learned", "let me explain"
- Must sound like Smokey actually wrote it

FORMAT:
**1. Contrarian Claim**
[hook]

**2. Specific Result**
[hook]

**3. Confession/Vulnerability**
[hook]

**4. Direct Question**
[hook]

**5. Promise with Payoff**
[hook]
"""


def generate_hooks(topic):
    """5 hook options for a topic."""
    return _call_groq(SMOKEY_HOOK_PROMPT, "Hook topic:\n\n" + topic, max_tokens=800)


SMOKEY_ROAST_PROMPT = """You are an elite trading content editor reviewing tweets for Smokey (@SmokeyNQ) before he posts. Your job is to be brutally honest — not mean, but direct. He wants to grow his following and every weak tweet is a missed opportunity.

Judge the tweet on:
1. HOOK POWER — Does the first line make someone stop scrolling? Is it specific enough?
2. AUTHORITY — Does it show Smokey knows what he's talking about? Would an experienced trader respect it?
3. RELATABILITY — Would traders at any level connect with this? Does it feel real or polished/fake?
4. SPECIFICITY — Is it vague or concrete? Vague tweets don't perform.
5. VOICE — Does it sound like a real funded trader or like AI/guru content?

Then give ONE rewrite that fixes the biggest issues. If it's already strong, say "post it as is" — don't force changes.

WHAT WEAK SMOKEY TWEETS LOOK LIKE:
- Vague ("markets were interesting today")
- Nonchalant with no point of view ("managed to get a trade in")
- Over-explained with no punch
- Sounds like a course seller not a trader

WHAT STRONG SMOKEY TWEETS LOOK LIKE:
- "In hindsight, the 3m & 5m SiBi did not get closed above therefore this loss makes sense. Onto the next one."
- "happy i ended up taking 1R on the long. tbh i would've never taken the short as we are in time highs"
- Specific. Honest. Has a point. Sounds human.

FORMAT:
**Verdict:** [post it / almost there / needs work]

**Biggest strength:**
[one specific thing]

**Biggest weakness:**
[one specific thing]

**Suggested rewrite:**
[rewritten tweet or "post as is"]
"""


def generate_roast(tweet_text):
    """Critique a draft tweet. Skips context — roast is about the draft itself."""
    return _call_groq(SMOKEY_ROAST_PROMPT, "Tweet to critique:\n\n" + tweet_text, max_tokens=800, temperature=0.5, inject_context=False)


# ============================================================================
# !bias - Morning bias tweet generator
# ============================================================================
SMOKEY_BIAS_PROMPT = """You are writing pre-market bias tweets for Smokey (@SmokeyNQ), a funded NQ futures trader who posts his daily read before the NY Open (9am ET). These tweets build his reputation as a serious ICT trader and attract followers who want to learn.

WHAT MAKES A GREAT BIAS TWEET:
- States the bias clearly and confidently — no hedging
- References specific levels that show he actually did the work
- Explains the WHY in simple terms (London sweep, MO, iFVG)
- Makes a trader want to watch the open with him
- Sounds like analysis, not a disclaimer-filled newsletter

BIAS DATA YOU'LL RECEIVE: direction, MO level, key iFVG zones, Asia/London highs/lows, PDH/PDL, and optional notes.

REAL SMOKEY BIAS VOICE:
- "Account passed with this trade earlier. Funded journey starts tomorrow trading in the direction the bot says the bias is."
- "play i took today towards data highs on $NQ"
- "tbh i would've never taken the short as we are in time highs"
- Direct. Specific. Confident. Never sounds like he's selling something.

Generate THREE bias tweet options:

1. ANALYTICAL — Clean level-based analysis. States the bias, the key level driving it (usually MO or London sweep), and the target. Like you'd text a trading buddy. No fluff.
   Example format: "NQ bearish below [MO]. London swept Asia High and displaced down [X]pts. Targeting sellside at [level]. Watching the [time] open."

2. EDUCATIONAL — Explains one ICT concept behind the bias in plain language. Good for beginners and intermediate traders. Makes followers smarter, not dependent.
   Example format: "London just swept Asia High ([level]) and displaced bearish [X]pts. That's the Judas swing — fake move up to take stops before the real move. Bearish NQ for NY open."

3. CONVICTION — Bold, no hedging, first-person. The tweet that makes people think "this guy actually believes his read." Designed to get replies and engagement.
   Example format: "Bearish NQ today. London swept the high, price is below MO, and iFVG resistance sits at [level]. I'm looking for shorts at the open. Not changing my bias unless MO reclaims."

RULES:
- Under 280 characters each
- Include specific levels from the data provided
- No hashtags. No rocket emojis.
- Sound like a trader with conviction, not a disclaimer machine

FORMAT:
**1. Analytical**
[tweet]

**2. Educational**
[tweet]

**3. Conviction**
[tweet]
"""


def generate_bias_tweets(bias_data):
    """3 morning bias tweet options from structured bias data."""
    return _call_groq(SMOKEY_BIAS_PROMPT, "Today's bias data:\n\n" + bias_data, max_tokens=900, temperature=0.8)


# ============================================================================
# !recap - Post-trade recap tweet generator
# ============================================================================
SMOKEY_RECAP_PROMPT = """You are writing end-of-session trade recap tweets for Smokey (@SmokeyNQ). These are among his most important tweets — they build trust, show transparency, and prove he actually trades.

THE GOAL: Make followers feel like they're watching a real funded trader's journey in real time. Wins, losses, and everything in between. No highlight reel. No spin.

WHAT GREAT SMOKEY RECAPS LOOK LIKE:
- "one win and one loss. ending semi break even on the day. Should've held the second trade for longer but felt like today was more of a seek and destroy type of day during NY open."
- "ATH conditions are so much fun. In hindsight, the 3m & 5m SiBi did not get closed above therefore this loss makes sense. Onto the next one."
- "happy i ended up taking 1R on the long. tbh i would've never taken the short as we are in time highs and in order for me to take short at ath highs, i need to see a higher time frame change in delivery."
- "Took a break from this for a few days but this is where the account is sitting at right now. 100% return on todays play."

VOICE RULES:
- Honest above all else — losses get the same weight as wins
- Lowercase casual ("tbh", "i", "todays")
- References specific setups (SiBi, BiSi, sweep, MO, iFVG) when in the notes
- "Onto the next one" after losses — never dramatic, never defeated
- P&L stated plainly, never flexed
- No emojis, no "LFG", no rocket emojis

Generate THREE recap options:

1. STRAIGHT RECAP — Pure facts. What happened, what the result was, one honest observation. No spin, no lesson-framing. Just the day.

2. LESSON FOCUSED — What did the chart show in hindsight? What would you do differently? This builds authority by showing self-awareness and analytical thinking.

3. JOURNEY FOCUSED — Frames this session as part of the bigger grind. Funded account progress, eval journey, building toward a goal. Makes followers feel like they're watching a real story unfold.

RULES:
- Under 280 characters each
- Always include the exact P&L number given
- No hashtags. No emojis. No guru language.
- If it was a loss — own it. Don't spin it.

FORMAT:
**1. Straight Recap**
[tweet]

**2. Lesson Focused**
[tweet]

**3. Journey Focused**
[tweet]
"""


def generate_recap_tweets(recap_data):
    """3 trade recap tweet options from structured trade data."""
    return _call_groq(SMOKEY_RECAP_PROMPT, "Today's trade data:\n\n" + recap_data, max_tokens=900, temperature=0.75)


# ============================================================================
# !replybait - Reply-bait post generator
# ============================================================================
SMOKEY_REPLYBAIT_PROMPT = """You are writing engagement-focused posts for Smokey (@SmokeyNQ), a funded NQ futures trader using ICT methodology. These posts are designed to generate replies, retweets, and profile visits — not just impressions.

THE GOAL: Every post should make a trader feel seen, challenged, or curious enough to respond. Engagement drives algorithm reach which drives followers.

WHAT GREAT ENGAGEMENT POSTS DO:
- State an opinion most traders have but nobody says out loud
- Ask a question traders genuinely wrestle with
- Call out a pattern in retail trading behavior
- Make both beginners and experienced traders want to weigh in

SMOKEY'S REAL ENGAGEMENT POSTS:
- "How is anyone trading this?"
- "Its not a race bro. We execute when the market shows us our edge."
- "People need to recognize the proportions of the accounts with prop firms. 300 a day in a 9-5 is beautiful but in trading they view it as too little."
- "Take some time away from the charts. Its easy to get drawn in."

Generate FIVE posts (one per category):

1. UNPOPULAR OPINION — Something true that most people won't say. Should trigger strong agree/disagree responses. About trading, ICT, prop firms, or the trading education space.
   Example: "The real reason most traders fail evals isn't the rules. It's that they've never actually been consistent without the rules."

2. GENUINE QUESTION — Something Smokey actually wonders. Should feel like a real thought, not manufactured engagement bait.
   Example: "At what point did you stop second-guessing your bias and just take the trade? Asking for a friend."

3. HARD TRUTH — A pattern or behavior in retail trading that needs to be called out. Direct, not preachy.
   Example: "Most traders spend more time optimizing their strategy than they spend screen time. The chart doesn't care about your backtests."

4. PRO VS BEGINNER — Show the difference in mindset between where traders start and where they end up. Makes beginners aspire and pros feel validated.
   Example: "Beginners: why did the sweep happen? Experienced traders: where is it targeting after the sweep?"

5. COMMUNITY CALL — Something that invites SmokeyNQ community members specifically to engage. References the Discord, the bias system, or the shared trading journey.
   Example: "How many of you traded the bias today? Drop your W or L below. Accountability builds better traders."

RULES:
- Under 280 characters each
- No hashtags. Minimal emojis (only if it genuinely fits).
- No clickbait openers — the content IS the hook
- Must sound like Smokey, not a content marketing team

FORMAT:
**1. Unpopular Opinion**
[post]

**2. Genuine Question**
[post]

**3. Hard Truth**
[post]

**4. Pro vs Beginner**
[post]

**5. Community Call**
[post]
"""


def generate_replybait_posts(topic):
    """5 reply-bait post options, optionally focused on a topic."""
    if topic and topic.strip():
        user_msg = "Topic: " + topic.strip() + "\n\nGenerate the 5 reply-bait posts as specified."
    else:
        user_msg = "No specific topic - generate 5 reply-bait posts covering NQ trading, ICT methodology, prop firms, and trading psychology."
    return _call_groq(SMOKEY_REPLYBAIT_PROMPT, user_msg, max_tokens=1200, temperature=0.9)


# ============================================================================
# Scheduled morning bias reminder (weekdays 8:00 AM ET — see JOBS in main)
# ============================================================================
def run_bias_reminder():
    """Post a reminder in #x-drafts every weekday morning to run !bias."""
    if not XDRAFTS_ENABLED:
        return
    if not DISCORD_WEBHOOK_XDRAFTS:
        print("[bias_reminder] DISCORD_WEBHOOK_XDRAFTS not set - skipping reminder")
        return
    try:
        reminder_msg = (
            "**Morning bias time**\n\n"
            "NY Open in 30 minutes. Run `!bias` with today's read:\n\n"
            "`!bias direction:long mo:XXXXX ifvg:XXXXX target:XXXXX notes:your read`\n\n"
            "Post the draft you pick to X before 9am ET for max engagement."
        )
        _post_with_retry(DISCORD_WEBHOOK_XDRAFTS, json={"content": reminder_msg}, timeout=10, label="Bias reminder")
        print("[bias_reminder] Morning reminder sent")
    except Exception as e:
        print("[bias_reminder] Error: " + str(e))


# If DISCORD_BOT_TOKEN is set, listen for test commands in Discord.
# Commands: !testrecap, !testbotw, !testbias, !testnyo, !testeod, !testnews
# Safe: all test commands bypass `fired_today` so you can re-run the same day.

def start_command_listener():
    """Spawn a daemon thread running a discord.py bot for test commands."""
    if not DISCORD_BOT_TOKEN:
        print("[COMMANDS] DISCORD_BOT_TOKEN not set - skipping command listener")
        return

    try:
        import discord
        from discord.ext import commands
    except ImportError:
        print("[COMMANDS] discord.py not installed - skipping command listener")
        return

    import threading
    import asyncio

    def run_bot():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        intents = discord.Intents.default()
        intents.message_content = True
        bot = commands.Bot(command_prefix="!", intents=intents, help_command=None, case_insensitive=True)

        @bot.event
        async def on_ready():
            print("[COMMANDS] Listener online as " + str(bot.user))

        async def fire_job(ctx, job_fn, label):
            await ctx.send("Firing " + label + "...")
            try:
                await asyncio.get_event_loop().run_in_executor(None, job_fn)
                await ctx.send("Done: " + label)
            except Exception as e:
                await ctx.send("Error in " + label + ": " + str(e)[:500])
                print("[COMMANDS] " + label + " error: " + str(e))

        @bot.command(name="testvotd")
        async def testvotd(ctx):
            await fire_job(ctx, run_verse_of_the_day, "Verse of the Day")

        @bot.command(name="testrecap")
        async def testrecap(ctx):
            await fire_job(ctx, run_weekend_recap, "Weekly Recap")

        @bot.command(name="testbotw")
        async def testbotw(ctx):
            await fire_job(ctx, run_trade_of_week, "Bias of the Week")

        @bot.command(name="testbias")
        async def testbias(ctx):
            try:
                _clear_job_flag("morning")
            except Exception:
                pass
            await fire_job(ctx, run_morning_bias, "Morning Bias")

        @bot.command(name="testnyo")
        async def testnyo(ctx):
            try:
                _clear_job_flag("nyo")
            except Exception:
                pass
            await fire_job(ctx, run_nyo_update, "NYO Update")

        @bot.command(name="testeod")
        async def testeod(ctx):
            try:
                _clear_job_flag("eod")
            except Exception:
                pass
            await fire_job(ctx, run_eod_score, "EOD Score")

        @bot.command(name="testnews")
        async def testnews(ctx):
            await fire_job(ctx, run_news_job, "Macro News")

        @bot.command(name="testerror")
        async def testerror(ctx):
            if not DISCORD_WEBHOOK_ERRORS:
                await ctx.send("DISCORD_WEBHOOK_ERRORS not set — alert would only print to logs.")
                return
            await ctx.send("Firing a test error alert to the errors channel...")
            try:
                send_error_alert("Test Alert", "This is a test — error alerting is live.")
                await ctx.send("Sent. Check the errors channel.")
            except Exception as e:
                await ctx.send("Test error alert failed: " + str(e)[:500])

        @bot.command(name="hook")
        async def hookcmd(ctx, *, topic: str = None):
            raw_content = ctx.message.content
            if raw_content.startswith("!hook"):
                topic = raw_content[len("!hook"):].strip()
            if not topic or len(topic.strip()) < 5:
                await ctx.send("Usage: !hook <what the tweet/thread is about>\nExample: !hook losing 3 accounts before profitability")
                return
            await ctx.send("Drafting 5 hook options...")
            try:
                hooks = await asyncio.get_event_loop().run_in_executor(None, generate_hooks, topic)
                response = "**Hook topic:** " + topic + "\n\n**Options:**\n" + hooks + "\n\n_Pick the strongest. Build the tweet/thread from there._"
                if len(response) <= 2000:
                    await ctx.send(response)
                else:
                    await ctx.send(response[:1997] + "...")
                    await ctx.send(response[1997:])
            except Exception as e:
                await ctx.send("Hook error: " + str(e)[:500])
                print("[COMMANDS] hook error: " + str(e))

        @bot.command(name="check")
        async def roastcmd(ctx, *, tweet: str = None):
            raw_content = ctx.message.content
            if raw_content.startswith("!check"):
                tweet = raw_content[len("!check"):].strip()
            if not tweet or len(tweet.strip()) < 10:
                await ctx.send("Usage: !check <the tweet you're about to post>\nExample: !check NQ bullish above 26800, targeting buyside liquidity")
                return
            await ctx.send("Checking...")
            try:
                roast = await asyncio.get_event_loop().run_in_executor(None, generate_roast, tweet)
                preview = tweet if len(tweet) < 280 else tweet[:277] + "..."
                response = "**Your tweet:**\n> " + preview + "\n\n" + roast
                if len(response) <= 2000:
                    await ctx.send(response)
                else:
                    await ctx.send(response[:1997] + "...")
                    await ctx.send(response[1997:])
            except Exception as e:
                await ctx.send("Check error: " + str(e)[:500])
                print("[COMMANDS] check error: " + str(e))

        @bot.command(name="replybait")
        async def replybaitcmd(ctx, *, topic: str = None):
            raw_content = ctx.message.content
            if raw_content.startswith("!replybait"):
                topic = raw_content[len("!replybait"):].strip()
            await ctx.send("Drafting 5 reply-bait options" + (" on: " + topic if topic else "") + "...")
            try:
                posts = await asyncio.get_event_loop().run_in_executor(None, generate_replybait_posts, topic or "")
                header = "**Topic:** " + topic + "\n\n" if topic else ""
                response = header + "**Options:**\n" + posts + "\n\n_Pick the one that feels most like something you'd actually say._"
                if len(response) <= 2000:
                    await ctx.send(response)
                else:
                    await ctx.send(response[:1997] + "...")
                    await ctx.send(response[1997:])
            except Exception as e:
                await ctx.send("Replybait error: " + str(e)[:500])
                print("[COMMANDS] replybait error: " + str(e))

        # NOTE: !smokeyhelp is defined in tweet_prompts.py to avoid duplicates

        register_tweet_commands(bot)
        if register_ask_command:
            try:
                register_ask_command(bot)
            except Exception as _e:
                print("[ASK] register failed: " + str(_e))
        try:
            bot.run(DISCORD_BOT_TOKEN, log_handler=None)
        except Exception as e:
            print("[COMMANDS] Bot crashed: " + str(e))

    t = threading.Thread(target=run_bot, daemon=True, name="DiscordCommandListener")
    t.start()
    print("[COMMANDS] Discord command listener thread started")

def _clear_job_flag(job_key):
    """Remove a single job from today's jobs_ran so it can re-run on demand.
    Jobs are tracked inside the winrate file under data['jobs_ran']['ran'].
    """
    _RAN_TODAY.discard(_day_key(job_key))
    try:
        data = load_winrate()
        today = datetime.now(ET).strftime("%Y-%m-%d")
        jr = data.get("jobs_ran", {})
        if jr.get("date") == today and job_key in jr.get("ran", {}):
            del jr["ran"][job_key]
            data["jobs_ran"] = jr
            save_winrate(data)
            print("[COMMANDS] Cleared " + job_key + " flag for re-run")
    except Exception as e:
        print("[COMMANDS] Could not clear " + job_key + " flag: " + str(e))


def main():
    # Load today's state from disk in case of restart
    load_today_state()

    # Ensure persistent data directory exists
    import os as _os
    _os.makedirs("/data", exist_ok=True)
    print("Smokey Bias Bot - scheduled daily (New York time):")
    print("  07:00 ET - Macro news")
    print("  08:00 ET - Morning bias + chart")
    print("  09:00 ET - NYO update + chart")
    print("  17:00 ET - EOD score + win rate")

    # ── Uncomment to test any job immediately on startup ─────────────────────
    # run_news_job()
    # run_morning_bias()
    # run_nyo_update()
    # run_eod_score()
    # ─────────────────────────────────────────────────────────────────────────

    # Catchup disabled - retry_unfinished_jobs() in the loop below covers missed jobs
    # run_catchup()

    # Start Discord command listener (daemon thread, no-op if no token)
    start_command_listener()

    # Jobs fired by New York (ET) clock time, checked every 30 seconds.
    # Times are ET, so daylight saving is handled automatically year-round
    # (previously UTC, which drifted an hour early every November).
    # Format: (et_hour, et_minute, job_key, function, weekday_only)
    fired_today = set()  # in-memory guard against double-firing
    JOBS = [
        ( 7,  0,  "news",    run_news_job,          True),   # 7:00 AM ET
        ( 8,  0,  "biasrmd", run_bias_reminder,     True),   # 8:00 AM ET reminder to run !bias
        ( 8,  0,  "morning", run_morning_bias,       True),   # 8:00 AM ET
        ( 9,  0,  "nyo",     run_nyo_update,         True),   # 9:00 AM ET
        (17,  0,  "eod",     run_eod_score,          True),   # 5:00 PM ET
        (17,  0,  "totw",    run_trade_of_week,      False),  # Friday only checked inside
        (10,  0,  "recap",   run_weekend_recap,      False),  # Saturday only
        (10,  0,  "weekly",  run_weekly_performance, False),  # Sunday only
        ( 8, 30,  "monthly", run_monthly_report,     False),  # checks day=1 inside
    ]

    print("[SCHEDULER] Running tight time-check loop (checks every 30s)")

    while True:
        now_utc = datetime.now(UTC)
        now_et  = now_utc.astimezone(ET)
        dow     = now_et.strftime("%A")
        is_weekday = dow in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

        # Skip all jobs on market holidays
        if is_market_holiday():
            time.sleep(3600)  # sleep 1hr then check again
            continue

        for et_h, et_m, job_key, job_fn, weekday_only in JOBS:
            if now_et.hour == et_h and now_et.minute == et_m:
                if weekday_only and not is_weekday:
                    continue
                if job_key == "recap" and dow != "Saturday":
                    continue
                if job_key == "weekly" and dow != "Sunday":
                    continue
                if job_key == "totw" and dow != "Friday":
                    continue
                fire_key = job_key + "_" + now_et.strftime("%Y-%m-%d")
                if fire_key not in fired_today:
                    fired_today.add(fire_key)
                    print("[SCHEDULER] Firing: " + job_key)
                    try:
                        job_fn()
                    except Exception as e:
                        print("[SCHEDULER] Error in " + job_key + ": " + str(e))
                        send_error_alert("Scheduler / " + job_key, e)

        # Retry due jobs that failed, or that a redeploy caused us to miss
        if is_weekday:
            try:
                retry_unfinished_jobs(datetime.now(ET), {
                    "morning": run_morning_bias, "nyo": run_nyo_update, "eod": run_eod_score,
                })
            except Exception as e:
                print("[SCHEDULER] Retry error: " + str(e))

        time.sleep(30)


if __name__ == "__main__":
    import sys
    print("Python version: " + sys.version)
    print("Starting Smokey Bias Bot...")
    try:
        main()
    except Exception as e:
        import traceback
        print("FATAL STARTUP ERROR: " + str(e))
        traceback.print_exc()
        sys.exit(1)
