"""ICT concept schema, loading, and de-duplication.

Shared by the education bot and validate_concepts.py. No Discord and no Redis.
"""

import hashlib
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONCEPTS_PATH = ROOT / "concepts.json"

REQUIRED_KEYS = (
    "id",
    "title",
    "category",
    "color",
    "definition",
    "how_to_use",
    "nq_tip",
    "timeframes",
    "type",
)

# Discord embed limits, with room for the field names and footer the bot adds.
LIMITS = {
    "title": 200,
    "category": 48,
    "definition": 900,
    "how_to_use": 900,
    "nq_tip": 900,
    "timeframes": 80,
    "type": 40,
    "source": 200,
}
MIN_LENGTH = {
    "title": 4,
    "category": 3,
    "definition": 40,
    "how_to_use": 40,
    "nq_tip": 40,
    "timeframes": 3,
    "type": 3,
    "source": 3,
}

ORIGINAL_COUNT = 47
# sha256 of the original 47 teaching fields. Migration depends on this order.
ORIGINAL_CONTENT_SHA256 = "554422597b7dadce984aa4966c0fd79a5ce70d112089174b146d6a7afdc6a33c"
MENTORSHIP_CATEGORY = "ICT 2022 Mentorship"
FUZZY_THRESHOLD = 0.86
UNUSED_GROW_THRESHOLD = 10
GROW_BATCH = 20

STATIC_ID_RE = re.compile(r"^c\d{3,}$")
GEN_ID_RE = re.compile(r"^g\d{4,}$")

PALETTE = (
    0x00BFFF, 0x9B59B6, 0x1ABC9C, 0xF39C12, 0xE74C3C,
    0x2ECC71, 0x3498DB, 0xE67E22, 0xC0392B, 0x8E44AD,
    0x16A085, 0xD35400, 0x7F8C8D, 0x27AE60, 0x2980B9,
    0x00CED1, 0xFF6B6B, 0xF1C40F, 0xA569BD, 0x48C9B0,
    0x5DADE2, 0xF0B27A, 0x82E0AA, 0xEC407A, 0x26C6DA,
    0xB0BEC5, 0xA5D6A7, 0x80CBC4, 0xCE93D8,
)

_CONTENT_FIELDS = (
    "title",
    "category",
    "color",
    "definition",
    "how_to_use",
    "nq_tip",
    "timeframes",
    "type",
    "source",
)


def normalize_title(title):
    """Lowercase, drop emoji and punctuation, collapse whitespace."""
    text = str(title or "").lower().encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def titles_collide(left, right, threshold=FUZZY_THRESHOLD):
    a = normalize_title(left)
    b = normalize_title(right)
    if not a or not b:
        return True
    if a == b:
        return True
    if SequenceMatcher(None, a, b).ratio() >= threshold:
        return True
    # "Fair Value Gap" vs "Fair Value Gap (FVG)": the shorter title is the
    # longer one plus a short tail. Parallel names (buy model vs sell model)
    # are not subsets, so they stay distinct.
    left, right = a.split(), b.split()
    short, long_tokens = (left, right) if len(left) <= len(right) else (right, left)
    short_text, long_text = (a, b) if len(a) <= len(b) else (b, a)
    extra = len(long_tokens) - len(short)
    if len(short) >= 2 and extra <= 2 and set(short).issubset(set(long_tokens)):
        if len(short_text) / max(len(long_text), 1) >= 0.7:
            return True
    return False


def is_duplicate_title(title, existing_titles, threshold=FUZZY_THRESHOLD):
    return any(titles_collide(title, other, threshold) for other in existing_titles)


def load_static_concepts(path=None):
    raw = Path(path or CONCEPTS_PATH).read_text(encoding="utf-8")
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("concepts.json must be a list")
    return data


def original_content_sha256(concepts):
    payload = []
    for concept in concepts[:ORIGINAL_COUNT]:
        payload.append({key: concept[key] for key in _CONTENT_FIELDS if key in concept})
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def footer_text(posted_count):
    return f"SmokeyNQ Education  ·  Concept {int(posted_count)}  ·  ICT Methodology"


def color_for(title):
    return PALETTE[sum(ord(ch) for ch in str(title)) % len(PALETTE)]


def _as_text(value):
    if isinstance(value, str):
        return value.strip()
    return ""


def validate_concept(concept, require_source=False, id_pattern=STATIC_ID_RE):
    errors = []
    if not isinstance(concept, dict):
        return ["concept is not an object"]
    for key in REQUIRED_KEYS:
        if key not in concept:
            errors.append(f"missing {key}")
    if errors:
        return errors

    concept_id = concept["id"]
    if not isinstance(concept_id, str) or not id_pattern.match(concept_id):
        errors.append(f"bad id {concept_id!r}")

    color = concept["color"]
    if isinstance(color, bool) or not isinstance(color, int) or not (0 <= color <= 0xFFFFFF):
        errors.append(f"bad color {color!r}")

    for key, limit in LIMITS.items():
        if key == "source" and not require_source and not concept.get("source"):
            continue
        if key == "source" and require_source and not _as_text(concept.get("source")):
            errors.append("missing source")
            continue
        if key not in concept:
            continue
        value = concept.get(key, "")
        if not isinstance(value, str):
            errors.append(f"{key} is not a string")
            continue
        stripped = len(value.strip())
        if stripped < MIN_LENGTH[key]:
            errors.append(f"{key} too short ({stripped})")
        if len(value) > limit:
            errors.append(f"{key} too long ({len(value)}>{limit})")

    blob = "".join(
        _as_text(concept.get(key))
        for key in ("title", "category", "type", "definition", "how_to_use", "nq_tip", "timeframes", "source")
    )
    if len(blob) > 5500:
        errors.append("embed text exceeds safe budget")
    return errors


def validate_library(concepts, min_count=150):
    errors = []
    if len(concepts) < min_count:
        errors.append(f"expected at least {min_count} concepts, found {len(concepts)}")
    if original_content_sha256(concepts) != ORIGINAL_CONTENT_SHA256:
        errors.append("the original 47 concepts were modified")

    seen_ids = set()
    titles = []
    for index, concept in enumerate(concepts):
        concept_id = concept.get("id") if isinstance(concept, dict) else ""
        require_source = True
        if isinstance(concept_id, str) and STATIC_ID_RE.match(concept_id):
            number = int(concept_id[1:])
            if number <= ORIGINAL_COUNT:
                require_source = False
            if number != index + 1:
                errors.append(f"{concept_id} is not in id order at position {index + 1}")
        local = validate_concept(concept, require_source=require_source)
        for err in local:
            errors.append(f"{concept_id or index}: {err}")
        if concept_id in seen_ids:
            errors.append(f"duplicate id {concept_id}")
        seen_ids.add(concept_id)
        titles.append(concept.get("title", "") if isinstance(concept, dict) else "")

    for i in range(len(titles)):
        for j in range(i + 1, len(titles)):
            if titles_collide(titles[i], titles[j]):
                errors.append(f"titles collide: {titles[i]!r} vs {titles[j]!r}")
    return errors


def migrate_used_indices(state, concepts):
    """Map legacy used_indices onto stable ids once. Keeps the old list."""
    state = dict(state or {})
    used_ids = list(state.get("used_ids") or [])
    seen = set(used_ids)
    if not state.get("indices_migrated"):
        index_to_id = {}
        for concept in concepts:
            concept_id = concept.get("id", "")
            if isinstance(concept_id, str) and STATIC_ID_RE.match(concept_id):
                number = int(concept_id[1:])
                if 1 <= number <= ORIGINAL_COUNT:
                    index_to_id[number - 1] = concept_id
        for index in state.get("used_indices") or []:
            if isinstance(index, int) and index in index_to_id:
                concept_id = index_to_id[index]
                if concept_id not in seen:
                    used_ids.append(concept_id)
                    seen.add(concept_id)
        if "posted_count" not in state:
            legacy = [index for index in (state.get("used_indices") or []) if isinstance(index, int)]
            state["posted_count"] = len(legacy)
        state["indices_migrated"] = True
    state["used_ids"] = used_ids
    state.setdefault("posted_count", 0)
    state.setdefault("used_indices", list(state.get("used_indices") or []))
    return state


def choose_concept(concepts, used_ids, rng):
    """Pick an unused concept, preferring ICT 2022 Mentorship entries."""
    used = set(used_ids or [])
    unused = [concept for concept in concepts if concept.get("id") not in used]
    if not unused:
        return None
    mentorship = [concept for concept in unused if concept.get("category") == MENTORSHIP_CATEGORY]
    return rng.choice(mentorship or unused)


def next_gen_sequence(state, generated):
    seq = int((state or {}).get("next_gen_seq") or 1)
    for concept in generated or []:
        match = re.fullmatch(r"g(\d+)", str(concept.get("id", "")))
        if match:
            seq = max(seq, int(match.group(1)) + 1)
    return seq


def prepare_generated(raw_concepts, existing, next_seq):
    """Validate a Groq batch. Returns (accepted, rejection notes, next seq)."""
    accepted = []
    rejected = []
    if not isinstance(raw_concepts, list):
        return [], ["response was not a list"], next_seq

    titles = [concept.get("title", "") for concept in existing]
    seq = next_seq
    for item in raw_concepts:
        if len(accepted) >= GROW_BATCH:
            break
        if not isinstance(item, dict):
            rejected.append("entry was not an object")
            continue
        title = _as_text(item.get("title"))
        if len(normalize_title(title)) < 10:
            rejected.append(f"title too thin: {title!r}")
            continue
        batch_titles = titles + [concept["title"] for concept in accepted]
        if is_duplicate_title(title, batch_titles):
            rejected.append(f"duplicate title: {title}")
            continue
        category = _as_text(item.get("category")) or "ICT Practice"
        if category == MENTORSHIP_CATEGORY:
            category = "ICT Practice"
        concept = {
            "id": f"g{seq:04d}",
            "title": title,
            "category": category,
            "color": color_for(title),
            "definition": _as_text(item.get("definition")),
            "how_to_use": _as_text(item.get("how_to_use")),
            "nq_tip": _as_text(item.get("nq_tip")),
            "timeframes": _as_text(item.get("timeframes")),
            "type": _as_text(item.get("type")),
            "source": _as_text(item.get("source")),
            "generated": True,
        }
        local = validate_concept(concept, require_source=True, id_pattern=GEN_ID_RE)
        if "nq" not in concept["nq_tip"].lower():
            local.append("nq_tip does not mention NQ")
        if local:
            rejected.append(f"{title}: {'; '.join(local)}")
            continue
        accepted.append(concept)
        seq += 1
    return accepted, rejected, seq
