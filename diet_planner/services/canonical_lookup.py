"""
Resolve free-text ingredient names (as emitted by the LLM or scraped) to a
CanonicalIngredient row. Used by the pricing pipeline to read the
is_pantry_staple flag and other catalog-level metadata for a shopping-list line,
and by the recipe-grounding curation pipeline to decide whether a curated
ingredient maps to a buyable catalog ingredient.

Matching strategy (first hit wins):
  1. Exact (case-insensitive) on CanonicalIngredient.name / name_cs / name_sk.
  2. Exact (case-insensitive) on IngredientAlias.alias.
  3. Normalized match: scraped/LLM names carry prep + quality descriptors that
     defeat exact matching ("olivový olej, kvalitní", "čerstvě mletý černý pepř",
     "kuřecí prsa nebo stehna", "smetana ke šlehání 33%"). We strip those down to
     a base key and compare against the same key computed for every canonical
     name + alias. The normalized index is built once per process and cached.

Returns None if no match — callers must handle that as "not a staple / not
catalog-mapped, treat as a normal grocery item".
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Dict, Optional

from django.db.models import Q

from diet_planner.models import CanonicalIngredient, IngredientAlias


# Prep / quality / state words that describe an ingredient without changing what
# you buy. Stripped (as whole tokens) when normalizing for the fallback match.
# Covers the Czech gender/number variants we actually see from the rewrite step.
_MODIFIER_WORDS = {
    # freshness / state
    "čerstvý", "čerstvá", "čerstvé", "čerstvě", "čerstvého", "čerstvou",
    "sušený", "sušená", "sušené", "sušeného",
    "mražený", "mražená", "mražené",
    "vařený", "vařená", "vařené", "vychlazený", "vychlazená", "vychlazené",
    "pečený", "pečená", "pečené", "pražený", "pražená", "pražené",
    "uzený", "uzená", "uzené",
    "uvařený", "uvařená", "uvařené", "uvařeného",  # cooked (sibling of vařený)
    "opražený", "opražená", "opražené", "opraženého",  # toasted (sibling of pražený)
    "opečený", "opečená", "opečené",  # pan-toasted (bread/baguette) — still the bread
    "grilovaný", "grilovaná", "grilované",  # grilled — a cooking method, not a product
    "studený", "studená", "studené",  # cold (fridge state) — same product
    "nastrouhaný", "nastrouhaná", "nastrouhané",  # grated (sibling of strouhaný)
    "rozmačkaný", "rozmačkaná", "rozmačkané",  # mashed: mashed banana/avocado is still the fruit
    "rozdrobený", "rozdrobená", "rozdrobené",  # crumbled: crumbled feta is still feta
    "natvrdo",  # hard-boiled (eggs) — a prep state, not a different product
    "rozpuštěný", "rozpuštěná", "rozpuštěné", "rozpuštěného",  # melted X is still X
    "vlažný", "vlažná", "vlažné", "teplý", "teplá", "teplé",  # lukewarm / warm
    "nakládaný", "nakládaná", "nakládané", "sterilovaný", "sterilovaná", "sterilovaný",
    # cut / form
    "mletý", "mletá", "mleté", "mletého", "mleně",
    "celý", "celá", "celé", "celého",
    "drcený", "drcená", "drcené",
    "krájený", "krájená", "krájené", "nakrájený", "nakrájená", "nakrájené",
    "sekaný", "sekaná", "sekané", "nasekaný", "nasekaná", "nasekané",
    "strouhaný", "strouhaná", "strouhané",
    "plátky", "kostky", "nudličky", "vločky",  # only when trailing; harmless as tokens
    # fat / quality / size
    "plnotučný", "plnotučná", "plnotučné", "polotučný", "polotučná", "polotučné",
    "kvalitní", "extra", "panenský", "panenská", "panenské", "pevný", "pevná", "pevné",
    "jemný", "jemná", "jemné", "velký", "velká", "velké", "malý", "malá", "malé",
    "střední",  # medium: a size, not a different product ("střední žlutá cibule")
    "přírodní", "blanšírovaný", "blanšírovaná", "blanšírované",  # natural / blanched
    "kvašený", "kvašená", "kvašené", "křupavý", "křupavá", "křupavé",
    "krémový", "krémová", "krémové",  # creamy peanut butter -> peanut butter
    "neslazený", "neslazená", "neslazené",  # unsweetened: same SKU at the till
    "zralý", "zralá", "zralé", "zralého", "zralou",  # ripe: state, not identity
    "vyzrálý", "vyzrálá", "vyzrálé", "vyzrálého",  # fully ripe (sibling of zralý)
    "jemně",  # finely (degree adverb on a cut) — "jemně nasekaná" → just the noun
    # retail descriptors seen on leaflet produce/meat that don't change identity
    "konzumní",  # "brambory konzumní" — table potatoes are just potatoes
    "raný", "raná", "rané",  # early (new-season) — same vegetable
    "kuchyňský", "kuchyňská", "kuchyňské",  # culinary (yellow cooking onion) — same onion
    "baby",  # "baby špenát" — still spinach
    "selský", "selská", "selské",  # farmhouse-style — same dairy product
    # batch-09 (2026-09-15): size / age / softened / retail-grade descriptors
    "menší", "větší",  # smaller / larger — a size, like malý/velký
    "mladý", "mladá", "mladé",  # young (zucchini, potatoes, spinach) — same vegetable
    "změklý", "změklá", "změklé", "změkčený", "změkčená", "změkčené",  # softened butter is butter
    "lahůdkový", "lahůdková", "lahůdkové",  # deli-grade — same onion / cucumber
    "hlávkový", "hlávková", "hlávkové",  # head (cabbage/lettuce/savoy) — same vegetable
    "netučný", "netučná", "netučné", "nízkotučný", "nízkotučná", "nízkotučné",  # fat grade of tvaroh/jogurt
    "tučný", "tučná", "tučné",
    "vcelku",  # "in one piece" (ham/cheese) — a cut, not a product
    "pravý", "pravá", "pravé",  # "genuine" Greek yoghurt is Greek yoghurt
    "hladkolistý", "hladkolistá", "hladkolisté",  # flat-leaf parsley is parsley
    # generic head-nouns that don't change identity
    "maso", "koření",
    # bare connectors that survive a list ("rýže vařená a vychlazená")
    "a", "i", "s", "se", "z",
    "al", "dente",  # "těstoviny uvařené al dente" — a doneness note
    # english fall-throughs
    "fresh", "dried", "ground", "whole", "chopped", "sliced", "minced", "grated",
    "large", "small", "extra", "virgin", "fine", "frozen", "cooked",
}

# Store/producer brand + grade labels. These never change *what* you buy, but
# they wreck the normalized-multiset match for scraped leaflet names — plain
# "Avokádo" resolves, "Avokádo bio Nature's Promise" did not. Stripped as whole
# tokens, exactly like _MODIFIER_WORDS. Kept separate for clarity/maintenance.
# Only brands that are unambiguously NOT an ingredient word belong here.
_BRAND_WORDS = {
    # grade / label markers
    "bio", "premium", "finest", "exclusive", "deluxe", "standard",
    # CZ store private labels & dairy/bakery producers seen on leaflets
    "pilos", "milbona", "clever", "boni", "olma", "olmais", "hollandia",
    "danone", "activia", "choceňský", "choceňská", "milko", "madeta",
    "laktos", "penam", "odkolek", "breadway", "tesco", "kunín", "kunin",
    "nature's", "natures", "promise", "karlova", "koruna",
}


# Prepositional / descriptor tails: everything from these markers onward is a
# preparation note, not part of the ingredient identity.
#   "olej na smažení" -> "olej",  "smetana ke šlehání" -> "smetana"
# Canned / tinned markers, wherever they sit in the line: "z konzervy",
# "v plechovce", "konzervovaná", "(z plechovky)". Folded into one token.
CANNED_TOKEN = "konzerva"
_CANNED_MARK = re.compile(r"konzerv\w*|plechov\w*")

_TAIL_MARKERS = re.compile(
    r"\s+(?:na\s|ke\s|ku\s|k\s|z\s+konzervy|z\s+plechovky"
    r"|v\s+konzervě|v\s+plechovce|v\s+nálevu|do\s)",
)


# Cooked-state words that tier 3 discards. When one was dropped and the resolved
# canonical has a cooked sibling, the cooked row is the right one (its per-100 g
# nutrition differs a lot from the dry product's).
_COOKED_WORD = re.compile(r"\b(?:před)?u?vařen\w*", re.IGNORECASE)

# Explicit base -> cooked/canned slug map, used when the sibling is not simply
# `<slug>-cooked`. The catalog has no parent/sibling field to drive this.
COOKED_SIBLINGS = {
    'rice-basmati': 'rice-cooked', 'rice-jasmine': 'rice-cooked',
    'brown-rice': 'brown-rice-cooked',
    'pasta': 'pasta-cooked', 'pasta-spaghetti': 'pasta-cooked', 'pasta-penne': 'pasta-cooked',
    'quinoa': 'quinoa-cooked', 'chickpeas': 'chickpeas-canned',
}


def _prefer_cooked_sibling(ci: CanonicalIngredient, raw: str) -> CanonicalIngredient:
    """Tier-3 only: swap to the cooked sibling when a cooked descriptor was stripped."""
    if not _COOKED_WORD.search(raw):
        return ci
    slug = getattr(ci, 'slug', '') or ''
    for sib in (COOKED_SIBLINGS.get(slug), f"{slug}-cooked"):
        if sib and sib != slug:
            hit = CanonicalIngredient.objects.filter(slug=sib).first()
            if hit is not None:
                return hit
    return ci


def _strip_descriptors(raw: str) -> str:
    """Reduce a free-text ingredient name to an order-independent base key.

    Czech grocery names appear in both word orders ("černý pepř" vs
    "pepř černý mletý", "hladká mouka" vs "mouka hladká"), so after stripping
    descriptors we sort the remaining tokens — the key is a multiset of content
    words, not a phrase. This makes the match robust to word order.
    """
    s = raw.lower().strip()
    # Canned/tinned is part of the identity (konzervovaná rajčata are not
    # rajčata), but the marker sits in a tail or after a comma that the steps
    # below discard. Remember it now, re-attach it as one token at the end;
    # resolve_canonical retries without it when no canned variant exists.
    canned = bool(_CANNED_MARK.search(s))
    s = re.sub(r"\(.*?\)", " ", s)            # drop parentheticals
    s = s.split(",")[0]                        # drop post-comma descriptor
    parts = re.split(r"\bnebo\b|\bor\b|/", s)  # "x nebo y" -> first option
    s = parts[0]
    if len(parts) > 1:
        first_tokens = parts[0].split()
        # "kokosový nebo olivový olej": the head noun ("olej") is shared and
        # trails the *last* option. When the first option is a lone adjective
        # (Czech acute ending ý/á/é — nouns like "máslo"/"olej"/"sůl" lack it),
        # it has no head noun of its own, so borrow the trailing one.
        if len(first_tokens) == 1 and re.search(r"[ýáé]$", first_tokens[0]):
            last_tokens = parts[-1].split()
            if last_tokens:
                s = f"{first_tokens[0]} {last_tokens[-1]}"
    s = _TAIL_MARKERS.split(s)[0]              # drop prepositional tails
    s = re.sub(r"\s*\d+([.,]\d+)?\s*%?", " ", s)  # drop quantities / percentages
    s = re.sub(r"[¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞]", " ", s)  # drop unicode vulgar fractions
    tokens = [
        t for t in re.split(r"[\s]+", s.strip())
        if t and t not in _MODIFIER_WORDS and t not in _BRAND_WORDS
        and not _CANNED_MARK.match(t)
    ]
    if canned and tokens:
        tokens.append(CANNED_TOKEN)
    return " ".join(sorted(tokens)).strip()


def fold_diacritics(text: str) -> str:
    """ASCII-fold Czech diacritics ("kuřecí" -> "kureci"). Users routinely
    type without them; both sides of a match must fold identically."""
    return "".join(
        c for c in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(c)
    )


# Folded Czech case/number endings, longest first. A light stemmer, not a
# morphology: it only has to make "kuřecí prsa / prso / prsou / prsíčko" agree.
_CS_ENDINGS = ("atech", "ovych", "ovymi", "ovou", "ych", "ich", "ymi", "imi",
               "ami", "ach", "ech", "ove", "ova", "ovy", "ovi", "ou", "um",
               "em", "om", "ho", "mu", "a", "e", "i", "o", "u", "y")
_CS_DIMINUTIVES = ("ick", "eck")
_CS_MIN_STEM = 3


def czech_stem(word: str) -> str:
    """Folded stem of one Czech word: "kuřecích" -> "kurec", "prsíčko" -> "prs".
    Never shortens below three letters, so short words stay themselves."""
    w = fold_diacritics(word.lower().strip())
    for suffixes in (_CS_ENDINGS, _CS_DIMINUTIVES):
        for end in suffixes:
            if w.endswith(end) and len(w) - len(end) >= _CS_MIN_STEM:
                w = w[: -len(end)]
                break
    return w


def czech_stems(text: str) -> frozenset:
    return frozenset(czech_stem(t) for t in re.findall(r"\w+", text.lower()) if t)


@lru_cache(maxsize=1)
def _normalized_index() -> Dict[str, int]:
    """Map normalized-key -> CanonicalIngredient id, over all names + aliases.

    Built once per process; call `clear_cache()` after seeding new rows in the
    same process. Lossless keys (the text IS the key) are inserted before keys
    that stripping produced, so "sušená rajčata" can never own the bare
    "rajčata" key; within a pass the dict keeps the first writer (setdefault).
    Each key is also registered ASCII-folded so accent-free input resolves;
    setdefault keeps exact keys authoritative over folded ones.
    """
    index: Dict[str, int] = {}

    def add(text: str, ci_id: int, *, exact_only: bool) -> None:
        key = _strip_descriptors(text or "")
        if not key:
            return
        # A key that lost no words is the entry's own name ("rajčata" ->
        # "rajčata"); a key produced by stripping ("sušená rajčata" ->
        # "rajčata") must never outrank it, whatever the insertion order.
        # Pass 1 registers only lossless keys, pass 2 fills the gaps.
        lossless = len(key.split()) == len(re.findall(r"\w+", (text or "").lower()))
        if exact_only and not lossless:
            return
        index.setdefault(key, ci_id)
        folded = fold_diacritics(key)
        if folded != key:
            index.setdefault(folded, ci_id)

    rows = list(CanonicalIngredient.objects.all().values("id", "name", "name_cs", "name_sk"))
    aliases = list(IngredientAlias.objects.all().values("canonical_ingredient_id", "alias"))
    for exact_only in (True, False):
        for ci in rows:
            for field in ("name_cs", "name", "name_sk"):
                add(ci[field], ci["id"], exact_only=exact_only)
        for al in aliases:
            add(al["alias"], al["canonical_ingredient_id"], exact_only=exact_only)
    return index


def clear_cache() -> None:
    """Drop the cached normalized index (call after seeding canonical rows)."""
    _normalized_index.cache_clear()


def resolve_canonical(name: str) -> Optional[CanonicalIngredient]:
    if not name:
        return None
    needle = name.strip()
    if not needle:
        return None

    # 1 + 2: exact match on canonical names, then aliases (fast path). Tried
    # twice when the line carries a parenthetical: "uzené maso (např. uzené
    # ramínko nebo krkovice)" must reach the "uzené maso" alias, and tier 3
    # cannot rescue it because both words are stripped as modifiers there.
    bare = re.sub(r"\s+", " ", re.sub(r"\(.*?\)", " ", needle)).strip()
    for candidate in ([needle, bare] if bare and bare != needle else [needle]):
        ci = CanonicalIngredient.objects.filter(
            Q(name__iexact=candidate)
            | Q(name_cs__iexact=candidate)
            | Q(name_sk__iexact=candidate)
        ).first()
        if ci is not None:
            return ci

        alias = (
            IngredientAlias.objects
            .select_related('canonical_ingredient')
            .filter(alias__iexact=candidate)
            .first()
        )
        if alias is not None:
            return alias.canonical_ingredient

    # 3: normalized fallback — strip prep/quality descriptors and match on the
    # base key against the cached normalized index.
    key = _strip_descriptors(needle)
    if not key:
        return None
    keys = [key]
    tokens = key.split()
    if CANNED_TOKEN in tokens and len(tokens) > 1:
        # No canned variant in the dictionary -> fall back to the base product
        # ("cizrna z konzervy" -> chickpeas), as before this marker existed.
        keys.append(" ".join(t for t in tokens if t != CANNED_TOKEN))
    for k in keys:
        ci_id = _normalized_index().get(k)
        if ci_id is None:
            ci_id = _normalized_index().get(fold_diacritics(k))
        if ci_id is not None:
            ci = CanonicalIngredient.objects.filter(pk=ci_id).first()
            return _prefer_cooked_sibling(ci, needle) if ci is not None else None
    return None


def normalize_ingredient_entries(ingredients) -> list:
    """One ingredient shape, whatever produced the list.

    Curated recipes carry dicts ({name, quantity, unit, canonical?, optional?}).
    LLM-generated meals carry plain strings ("pappudia tofu (#2153)"). Consumers
    written against the corpus shape crashed on the generated one — prod
    2026-08-09, plan 140: every recipe endpoint returned a raw 500 from
    `ingredient.get('optional')`.

    Strings become `{'name': ...}`; blank and None entries are dropped, because
    a nameless ingredient can be neither priced nor bought and must not inflate
    a coverage denominator.
    """
    entries = []
    for entry in ingredients or []:
        if isinstance(entry, dict):
            entries.append(entry)
            continue
        if entry is None:
            continue
        text = str(entry).strip()
        if text:
            entries.append({'name': text})
    return entries
