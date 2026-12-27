"""
Recipe-grounding retrieval layer (Direction B, B3).

Turns plan constraints into concrete `CuratedRecipe` selections, then renders
each into the meal-object shape the rest of the pipeline already speaks (see
`services.meal_pool` and `llm_service.generate_slot_meal`).

Design (docs/recipe-grounding-plan.md §5/§6), deliberately simple — SQL filters
+ greedy assembly, no pgvector (premature for a few hundred rows):

  * HARD GATE (a recipe is eligible for a slot iff ALL hold):
      - status == published
      - the slot is in meal_types
      - dish_role can CARRY the slot (oběd needs a 'main'; snídaně needs a
        'breakfast' dish or a 'dessert'; večeře also takes a 'supper' dish or
        a 'soup'; a 'main' no longer carries snídaně; sides/dips never fill
        main slots; untagged '' passes until retag_dish_roles has run), with
        a select-time relaxation when a slot would otherwise starve
      - dietary_tags ⊇ the user's parsed restrictions
      - is_catalog_mapped(): every non-optional ingredient resolves to a
        canonical/catalog id. THIS is the gate that makes worldwide sourcing
        safe — an unbuyable recipe can never enter a plan.
  * SOFT RANK (higher = better): variety (penalise a cuisine/recipe already
    used in this plan), difficulty (prefer easy), popularity (usage_count),
    and optional calorie proximity to a per-meal target.
  * ASSEMBLY: greedy per position across the pool, avoiding repeats until
    the eligible pool is exhausted.

Integration (2026-09-29): the corpus is the PRIMARY source.
`select_recipes_for_pool` picks N recipes per slot; `services.meal_pool` fills
the remaining positions from the LLM one meal at a time.
"""
from __future__ import annotations

import logging
import math
import random
import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set

from django.conf import settings

from diet_planner.models import CanonicalIngredient, CuratedRecipe, DietaryGoal
from diet_planner.models.catalog import Availability
from diet_planner.services.canonical_lookup import czech_stems, fold_diacritics, resolve_canonical
from diet_planner.services.nutrition_lookups import nutrition_table
from diet_planner.services.allergens import allergens_for_goal, is_safe
from diet_planner.services.priloha import Side, pick_side, side_ingredient, side_meta, side_nutrition
from diet_planner.services.prompt_facets import (
    ENFORCEABLE_DIETARY_TAGS,
    PromptFacets,
    _coerce_time_minutes,
)

logger = logging.getLogger(__name__)


# Free-text dietary restrictions -> structured dietary_tags. Substring match,
# case-folded, Czech + English. Conservative: only tags we can enforce against
# the corpus's dietary_tags vocabulary.
_DIETARY_KEYWORDS: Dict[str, str] = {
    'vegan': 'vegan', 'vegán': 'vegan', 'rostlinn': 'vegan',
    'vegetari': 'vegetarian', 'bezmas': 'vegetarian',
    # Spaced phrasings ("bez masa"; SK "bez mäsa"). Not a bare 'bez mas' prefix:
    # Slovak "bez masla" (without butter) would wrongly become vegetarian.
    'bez masa': 'vegetarian', 'bez maso': 'vegetarian', 'bez mäsa': 'vegetarian',
    # 'lepk' covers "bez lepku", "lepku", "bezlepková"; 'lepok' is Slovak.
    'gluten': 'gluten_free', 'lepek': 'gluten_free', 'lepk': 'gluten_free',
    'lepok': 'gluten_free', 'bezlepk': 'gluten_free',
    'celiak': 'gluten_free',
    'lakt': 'dairy_free', 'dairy': 'dairy_free', 'bez mlék': 'dairy_free',
    'mléčn': 'dairy_free',
    'low carb': 'low_carb', 'low-carb': 'low_carb', 'keto': 'low_carb',
    'nízkosacharid': 'low_carb', 'sacharid': 'low_carb',
}

# Plan slot -> the meal_types value used in the corpus. Our slots already match
# the corpus vocabulary 1:1, but keep the indirection explicit.
_SLOT_TO_MEAL_TYPE = {
    'breakfast': 'breakfast',
    'lunch': 'lunch',
    'dinner': 'dinner',
    'small_meal': 'small_meal',
    'snack': 'snack',
}

# Which dish roles can CARRY each slot (Czech meal culture: oběd is a warm
# main; večeře may also be a quick supper dish or a soup; snídaně is its own
# family of dishes). None = no role gate. Untagged ('') always passes —
# rollout safety until `retag_dish_roles` has tagged the corpus. 'light' is
# the legacy breakfast+supper bucket and keeps its old reach until retagged.
_SLOT_ALLOWED_ROLES = {
    'breakfast': {'breakfast', 'dessert', 'light'},
    'lunch': {'main'},
    'dinner': {'main', 'supper', 'soup', 'light'},
    'small_meal': None,
    'snack': None,
}


def _role_allowed(slot: str, role: str) -> bool:
    allowed = _SLOT_ALLOWED_ROLES.get(slot)
    return allowed is None or not role or role in allowed


def parse_dietary_tags(text: Optional[str]) -> Set[str]:
    """Best-effort map free-text restrictions onto enforceable dietary_tags."""
    if not text:
        return set()
    low = text.casefold()
    return {tag for needle, tag in _DIETARY_KEYWORDS.items() if needle in low}


# Profile preference ids (login_app onboarding quiz) -> enforceable corpus tags.
# high_protein is deliberately absent: it is a preference, not a restriction —
# hard-gating it would starve the pool. Allergies without a corpus tag
# (nuts/eggs/fish/soy) cannot be enforced yet and are skipped.
_PROFILE_STYLE_TAGS = {
    'vegetarian': 'vegetarian',
    'vegan': 'vegan',
    'gluten_free': 'gluten_free',
    'keto': 'low_carb',
}
_PROFILE_ALLERGY_TAGS = {
    'gluten': 'gluten_free',
    'lactose': 'dairy_free',
}


def parse_derived_dietary_tags(text: Optional[str]) -> Set[str]:
    """Read back the tags persisted by `store_derived_dietary_tags`.

    Exact comma-separated slugs, NOT the fuzzy matching `parse_dietary_tags`
    does: that one maps the substring 'sacharid' onto low_carb, which any
    sentence mentioning sacharidy would trip. Fine as a hint over a short
    restrictions field, catastrophic over a whole prompt.
    """
    if not text:
        return set()
    return {t.strip() for t in text.split(',') if t.strip()} & ENFORCEABLE_DIETARY_TAGS


def store_derived_dietary_tags(goal, tags: Set[str]) -> None:
    """Persist prompt-stated restrictions on the goal so later machine gates can
    enforce what the generator honoured. Never raises and never widens: tags are
    only ever added, so a flaky extraction can't silently drop a restriction the
    user already has."""
    clean = {str(t).strip() for t in (tags or set())} & ENFORCEABLE_DIETARY_TAGS
    if not clean or not getattr(goal, 'pk', None):
        return
    merged = clean | parse_derived_dietary_tags(getattr(goal, 'derived_dietary_tags', None))
    value = ','.join(sorted(merged))
    if value == (goal.derived_dietary_tags or ''):
        return
    try:
        goal.derived_dietary_tags = value
        goal.save(update_fields=['derived_dietary_tags'])
        logger.info("derived_dietary_tags goal=%s tags=%s", goal.pk, value)
    except Exception:  # never break generation over a bookkeeping write
        logger.warning("derived_dietary_tags_save_failed goal=%s", goal.pk, exc_info=True)


def plan_time_budget(plan) -> Optional[int]:
    """The cooking-time cap the user stated in the plan prompt, read back off
    the plan's stored facets. None when no cap was stated.

    `grounding_debug` was written at generation and never read again, so a limit
    typed into the prompt applied to the generated plan and then evaporated:
    prod goal 141 asked for "max 30 minut" and the chef chat offered 35, 45 and
    90 minute swaps. Restrictions must outlive the turn that stated them — the
    same reason `required_tags_for_goal` reads `derived_dietary_tags` back.

    Never raises: a plan from before grounding, or with a half-written blob,
    reads as "no limit" rather than breaking the swap.
    """
    debug = getattr(plan, 'grounding_debug', None)
    if not isinstance(debug, dict):
        return None
    facets = debug.get('facets')
    if not isinstance(facets, dict):
        return None
    return _coerce_time_minutes(facets.get('max_time_minutes'))


def required_tags_for_goal(goal) -> Set[str]:
    """The effective hard dietary gate for a goal: free-text restrictions on the
    goal UNIONed with the user's live profile styles/allergies AND anything the
    user stated in the prompt itself (see `derived_dietary_tags`). Preferences
    the user stored once apply everywhere (generation, replace, refine) without
    re-stating them per plan; profile edits take effect immediately. Never
    raises — any missing/malformed piece just contributes nothing."""
    tags = parse_dietary_tags(getattr(goal, 'dietary_restrictions', None))
    tags |= parse_derived_dietary_tags(getattr(goal, 'derived_dietary_tags', None))
    try:
        prefs = goal.user.profile.dietary_preferences or {}
    except AttributeError:
        return tags
    if not isinstance(prefs, dict):
        return tags
    styles = prefs.get('dietary_styles')
    if isinstance(styles, list):
        tags |= {_PROFILE_STYLE_TAGS[s] for s in styles if s in _PROFILE_STYLE_TAGS}
    allergies = prefs.get('allergies')
    if isinstance(allergies, list):
        tags |= {_PROFILE_ALLERGY_TAGS[a] for a in allergies if a in _PROFILE_ALLERGY_TAGS}
    return tags


def published_pool(status: str = CuratedRecipe.Status.PUBLISHED) -> List[CuratedRecipe]:
    """All recipes of a status, loaded once. Membership in meal_types/dietary_tags
    is filtered in Python — JSONField `__contains` is unsupported on SQLite, and
    the corpus is small enough (a few hundred rows) that in-memory filtering is
    cheaper than the portability cost."""
    return list(CuratedRecipe.objects.filter(status=status))


def published_cuisine_vocab(
    *,
    status: str = CuratedRecipe.Status.PUBLISHED,
    pool: Optional[List[CuratedRecipe]] = None,
) -> List[str]:
    """Sorted distinct non-empty cuisines (lowercased) among published recipes."""
    recipes = pool if pool is not None else published_pool(status)
    return sorted({(r.cuisine or '').strip().lower() for r in recipes} - {''})


def _recipe_ingredient_tokens(recipe: CuratedRecipe) -> Set[str]:
    """Lowercased canonical + name tokens for ingredient matching."""
    tokens: Set[str] = set()
    for ing in (recipe.ingredients or []):
        for key in ('canonical', 'name'):
            val = ing.get(key)
            if val:
                tokens.add(str(val).strip().lower())
    return tokens


def _ingredient_present(needle: str, tokens: Set[str]) -> bool:
    return any(needle in tok for tok in tokens)


def _recipe_canonicals(recipe: CuratedRecipe) -> Set[str]:
    """Canonical ingredient slugs for a recipe — the unit for ingredient reuse.

    Using canonicals (not free-text names) means two recipes that both use
    chicken count as sharing it even if named differently.
    """
    out: Set[str] = set()
    for ing in (recipe.ingredients or []):
        c = ing.get('canonical')
        if c:
            out.add(str(c).strip().lower())
    return out


# Broad food-group words (EN + common Czech forms) -> CanonicalIngredient
# category. "maso nebo ryba" is a claim about ingredient CATEGORIES, not about
# any substring — the plan-131 bug was matching these as English substrings
# against Czech names (zero hits corpus-wide).
_WANTED_CATEGORY_WORDS: Dict[str, str] = {
    'meat': 'meat', 'maso': 'meat', 'masa': 'meat', 'masem': 'meat',
    'fish': 'fish', 'ryba': 'fish', 'ryby': 'fish', 'rybu': 'fish',
    'seafood': 'fish',
    'vegetable': 'vegetables', 'vegetables': 'vegetables',
    'zelenina': 'vegetables', 'zeleninu': 'vegetables', 'zeleniny': 'vegetables',
    'fruit': 'fruits', 'fruits': 'fruits', 'ovoce': 'fruits',
    'legumes': 'legumes', 'luštěniny': 'legumes',
    'nuts': 'nuts', 'ořechy': 'nuts',
    'egg': 'eggs', 'eggs': 'eggs', 'vejce': 'eggs',
    'dairy': 'dairy',
}

# Accent-free lookup ("lusteniny", "orechy") — folded keys must not shadow
# exact ones, so this is a separate fallback dict.
_WANTED_CATEGORY_WORDS_FOLDED = {
    fold_diacritics(k): v for k, v in _WANTED_CATEGORY_WORDS.items()
}


class WantedIngredientMatcher:
    """Match a user's ingredient tokens against a recipe's ingredients.

    Each token becomes one concept, resolved at build time (one DB pass):
      1. a broad food-group word ("maso", "fish") -> any ingredient whose
         canonical belongs to that CanonicalIngredient.category;
      2. a resolvable ingredient name ("rýže" -> canonical `rice`, grains) ->
         slug equality, or slug-token superset within the SAME category, so
         basmati-rice counts as rice but rice-vinegar (condiments) never does;
      3. otherwise a word-stem match on ingredient names/canonicals, so Czech
         case forms agree ("kuřecí prso" ~ "kuřecí prsa"); whole stems only,
         no substring false positives.

    `hits()` returns the number of DISTINCT concepts a recipe satisfies —
    the ranking weight in `score_recipe`, and the prompt-fit signal for the
    wanted-fit threshold in `select_recipes_for_pool`.
    """

    def __init__(self, concepts: List[tuple], slug_category: Dict[str, str]):
        self._concepts = concepts
        self._slug_category = slug_category

    @classmethod
    def build(cls, tokens) -> 'WantedIngredientMatcher':
        clean = {str(t).strip().lower() for t in (tokens or ()) if str(t).strip()}
        if not clean:
            return cls([], {})
        slug_category = dict(CanonicalIngredient.objects.values_list('slug', 'category'))
        concepts: List[tuple] = []
        for tok in sorted(clean):
            category = (_WANTED_CATEGORY_WORDS.get(tok)
                        or _WANTED_CATEGORY_WORDS_FOLDED.get(fold_diacritics(tok)))
            if category:
                concepts.append(('category', category))
                continue
            ci = resolve_canonical(tok)
            if ci is not None:
                concepts.append((
                    'canonical', ci.slug, ci.category, frozenset(ci.slug.split('-')),
                ))
                continue
            # Czech inflects: the reading may say "kuřecí prso" or "kuřecích
            # prsou" where the recipe says "kuřecí prsa". Match on word stems,
            # every stem of the token present in one ingredient line.
            concepts.append(('text', czech_stems(tok)))
        return cls(concepts, slug_category)

    def has_concepts(self) -> bool:
        return bool(self._concepts)

    def hits(self, recipe: CuratedRecipe) -> int:
        ings = recipe.ingredients or []
        slugs = [
            str(i.get('canonical')).strip().lower()
            for i in ings if i.get('canonical')
        ]
        texts = [
            str(i.get(key)).replace('-', ' ')
            for i in ings for key in ('name', 'canonical') if i.get(key)
        ]
        count = 0
        for concept in self._concepts:
            kind = concept[0]
            if kind == 'category':
                matched = any(self._slug_category.get(s) == concept[1] for s in slugs)
            elif kind == 'canonical':
                _, slug, category, slug_tokens = concept
                matched = any(
                    s == slug
                    or (slug_tokens <= set(s.split('-'))
                        and self._slug_category.get(s) == category)
                    for s in slugs
                )
            else:
                stems = concept[1]
                matched = bool(stems) and any(stems <= czech_stems(t) for t in texts)
            if matched:
                count += 1
        return count


def _facet_matcher(facets: PromptFacets, attr: str, tokens) -> WantedIngredientMatcher:
    """Build lazily, cache on the facets instance so per-candidate scoring in a
    max()/sorted() loop does the DB work exactly once per selection run."""
    matcher = facets.__dict__.get(attr)
    if matcher is None:
        matcher = WantedIngredientMatcher.build(tokens)
        facets.__dict__[attr] = matcher
    return matcher


def wanted_matcher(facets: PromptFacets) -> WantedIngredientMatcher:
    return _facet_matcher(facets, '_wanted_matcher', facets.wanted_ingredients)


def _avoided_matcher(facets: PromptFacets) -> WantedIngredientMatcher:
    return _facet_matcher(facets, '_avoided_matcher', facets.avoided_ingredients)


def recipe_matches_facets(recipe: CuratedRecipe, facets: PromptFacets) -> bool:
    """Hard gate: EXCLUSIONS only (issue #47 — restrictions gate, preferences
    rank). Gates on explicitly requested cuisine, a stated time limit, and
    avoided ingredients. Wanted ingredients rank in `score_recipe` instead."""
    if facets.cuisines:
        cuisine = (recipe.cuisine or '').strip().lower()
        if not cuisine or cuisine not in facets.cuisines:
            return False

    # Stated time budget is a hard cap; recipes with unknown time pass.
    if facets.max_time_minutes:
        total = recipe.total_time
        if total and total > facets.max_time_minutes:
            return False

    if facets.avoided_ingredients:
        tokens = _recipe_ingredient_tokens(recipe)
        if any(_ingredient_present(a, tokens) for a in facets.avoided_ingredients):
            return False
        # Substring is kept for backward compat; the matcher adds category /
        # canonical / Czech-aware avoidance ("nechci ryby" blocks all fish).
        if _avoided_matcher(facets).hits(recipe):
            return False
    return True


def eligible_recipes_for_slot(
    slot: str,
    required_tags: Set[str],
    *,
    pool: Optional[List[CuratedRecipe]] = None,
    status: str = CuratedRecipe.Status.PUBLISHED,
    exclude_ids: Optional[Set[int]] = None,
    facets: Optional[PromptFacets] = None,
    enforce_mapping: bool = True,
    enforce_roles: bool = True,
    exclude_families: Optional[Set[str]] = None,
    allergens: Iterable[str],
) -> List[CuratedRecipe]:
    """Recipes that pass the HARD GATE for one slot (incl. prompt facets).

    `allergens` is REQUIRED (no default): every caller must say what the goal
    may not contain — see `allergens.allergens_for_goal`. Allergens are never
    relaxed by any of the flags below.

    `enforce_mapping=False` relaxes ONLY the catalog-mapping gate — used for a
    user's own chat_web drafts (spec 2026-07-27, decision 1).
    `enforce_roles=False` relaxes ONLY the dish-role slot-fit gate — used as
    the select-time fallback when a slot has no role-appropriate candidates.
    `exclude_families` drops every recipe whose `dish_family` is in the set
    (plan-wide dedupe: lečo at lunch means no lečo at dinner). An empty family
    is never excluded — untagged rows must keep flowing.
    All other gates (slot, dietary, allergens, facets) always apply."""
    allergens = set(allergens or ())
    meal_type = _SLOT_TO_MEAL_TYPE.get(slot, slot)
    candidates = pool if pool is not None else published_pool(status)
    exclude_ids = exclude_ids or set()
    exclude_families = {f for f in (exclude_families or set()) if f}

    out: List[CuratedRecipe] = []
    for r in candidates:
        if r.id in exclude_ids:
            continue
        if r.dish_family and r.dish_family in exclude_families:
            continue
        if meal_type not in (r.meal_types or []):
            continue
        if enforce_roles and not _role_allowed(slot, r.dish_role or ''):
            continue
        if not required_tags.issubset(set(r.dietary_tags or [])):
            continue
        if enforce_mapping and not r.is_catalog_mapped():
            continue
        # Unshoppable in an ordinary Czech supermarket. Unconditional: after
        # unpublish_unshoppable this is belt-and-braces for published rows, but
        # it still covers the enforce_mapping=False chat-draft path.
        if r.shopping_difficulty == Availability.SPECIALTY:
            continue
        if allergens and not is_safe(r, allergens):
            continue
        if facets is not None and not recipe_matches_facets(r, facets):
            continue
        out.append(r)
    return out


# One matched wanted concept must outrank the sum of all comfort terms.
_WANTED_HIT_WEIGHT = 20.0

# Novelty: a recipe this user was already served recently ranks below fresh
# near-peers, but the penalty stays under _WANTED_HIT_WEIGHT so prompt fit
# still wins ("kuřecí" beats a fresh cabbage salad even on a repeat).
_RECENT_SERVE_PENALTY = 8.0

# Demand: what CZ/SK households search for (data/demand_map_cz.yaml, copied
# onto CuratedRecipe by attach_demand_terms). Log-scaled so guláš (100),
# svíčková (58) and lečo (20) all read as "wanted"; capped at the anchor.
# Sits BELOW _WANTED_HIT_WEIGHT (what the user asked for still wins) and
# ABOVE the ingredient-reuse cap (6.0): a wanted dish beats a cheap overlap,
# which reverses the mechanism that served lečo twice a day.
_DEMAND_WEIGHT = 8.0
# Peak month ±1: kapr in December, lečo in August.
_SEASON_BONUS = 2.0
# Owner's 1–5 rating, centred on 3: ±1 at most, i.e. inside _SAMPLING_WINDOW,
# so it only ever decides between near-tied recipes of the same dish.
_OWNER_RATING_STEP = 0.5


def _current_month() -> int:
    from django.utils import timezone
    return timezone.localdate().month


def _demand_terms(recipe: CuratedRecipe) -> float:
    """Demand + season + owner tiebreak; 0.0 for a recipe with no demand term."""
    score = 0.0
    demand = getattr(recipe, 'demand_score', None)
    if demand:
        score += _DEMAND_WEIGHT * math.log1p(min(demand, 100.0)) / math.log1p(100.0)
        peak = getattr(recipe, 'demand_peak_month', None)
        if peak:
            month = _current_month()
            if min(abs(month - peak), 12 - abs(month - peak)) <= 1:
                score += _SEASON_BONUS
    rating = getattr(recipe, 'owner_rating', None)
    if rating:
        score += _OWNER_RATING_STEP * (rating - 3)
    return score

# Shopping friction. At 1.0 per blocker a single blocker is exactly enough to
# push a findable recipe out of the _SAMPLING_WINDOW against an equally-scoring
# common one — it loses ties, which is the intent. Against _WANTED_HIT_WEIGHT
# (20.0) it is negligible, so it can never override what the user asked for.
_SHOPPING_BLOCKER_PENALTY = 1.0
_SHOPPING_PENALTY_CAP = 3.0

# Near-tied candidates (within this score distance of the top) are sampled,
# not argmax'd, so equally-good dishes rotate across plans instead of one
# fixed winner serving forever. Sized so deliberate orderings stay strict:
# wanted hits (20), cuisine variety (5), same-dish reuse (100), demand (up
# to 8, log), difficulty (2), strong ingredient reuse (up to 6) — and crucially the calorie
# size-sanity spread, now per-portion (a 307-kcal/portion side vs a
# 680-kcal/portion main at a 700 target differs by ~1.6, which must stay a
# deterministic win for the main).
_SAMPLING_WINDOW = 1.0

# How far back a user's plans count as "recent" for the novelty penalty.
_RECENT_SERVE_WINDOW_DAYS = 14


def recently_served_curated_ids(goal: Any, *, window_days: int = _RECENT_SERVE_WINDOW_DAYS) -> Set[int]:
    """CuratedRecipe ids served to this goal's user in their recent plans.

    Reads Recipe.curated_recipe_slug across the user's other goals inside the
    window. Never raises: goals without a persisted user (tests, simulation
    namespaces) yield an empty set — the penalty simply doesn't apply.
    """
    from datetime import timedelta

    from django.utils import timezone

    from diet_planner.models import Recipe

    user_id = getattr(goal, 'user_id', None)
    goal_pk = getattr(goal, 'pk', None)
    if not user_id or not goal_pk:
        return set()
    since = timezone.now() - timedelta(days=window_days)
    slugs = (
        Recipe.objects
        .filter(dietary_goal__user_id=user_id, created_at__gte=since)
        .exclude(dietary_goal_id=goal_pk)
        .exclude(curated_recipe_slug='')
        .values_list('curated_recipe_slug', flat=True)
    )
    return set(
        CuratedRecipe.objects.filter(slug__in=set(slugs)).values_list('id', flat=True)
    )

# Wanted tokens describe the plan's MAIN components ("maso nebo ryba" is about
# lunches/dinners, not breakfast or snacks) — the prompt-fit threshold below
# only applies to these slots.
_WANTED_FIT_SLOTS = ('lunch', 'dinner')


def score_recipe(
    recipe: CuratedRecipe,
    *,
    used_recipe_ids: Set[int],
    used_cuisines: Sequence[str],
    target_calories: Optional[float] = None,
    facets: Optional[PromptFacets] = None,
    used_canonicals: Optional[Set[str]] = None,
    recently_served_ids: Optional[Set[int]] = None,
    used_families: Optional[Mapping[str, int]] = None,
) -> float:
    """Soft-ranking score; higher is better."""
    score = 0.0

    # Novelty across plans: this user already got this dish recently.
    if recently_served_ids and recipe.id in recently_served_ids:
        score -= _RECENT_SERVE_PENALTY

    # Variety: strongly avoid the exact same dish twice; nudge away from a
    # cuisine already used in the plan so a week isn't monotone.
    if recipe.id in used_recipe_ids:
        score -= 100.0
    if recipe.cuisine and recipe.cuisine in used_cuisines:
        score -= 5.0 * list(used_cuisines).count(recipe.cuisine)

    # Dish family across the plan: a second guláš this week ranks below a
    # fresh dish, but stays under the wanted-ingredient weight so "chci guláš"
    # still wins. Same-day repeats are excluded before scoring, not here.
    if used_families and recipe.dish_family:
        repeats = used_families.get(recipe.dish_family, 0)
        score -= min(_RECENT_SERVE_PENALTY * repeats, 2 * _RECENT_SERVE_PENALTY)

    # Difficulty: prefer easy (novice-friendly is the whole point).
    if recipe.difficulty == CuratedRecipe.Difficulty.EASY:
        score += 2.0

    # Shopping friction: prefer a dish the user can buy in one stop. Driven by
    # the blocker list, not the tier, so an 'unrated' row (the model default,
    # i.e. merely not-yet-recomputed) costs nothing.
    if (getattr(settings, 'AVAILABILITY_RANKING_ENABLED', False)
            and recipe.shopping_difficulty != Availability.COMMON):
        score -= min(
            len(recipe.shopping_blockers or []) * _SHOPPING_BLOCKER_PENALTY,
            _SHOPPING_PENALTY_CAP)

    # Optional macro fit: closeness of PER-PORTION calories to the per-meal
    # target. base_nutrition is whole-recipe (per base_servings) — comparing
    # totals made 1-2 serving sides look like perfect mains (goal 133).
    if target_calories:
        per_portion = per_portion_calories(recipe)
        if per_portion:
            rel = abs(per_portion - target_calories) / target_calories
            score += max(0.0, 3.0 * (1.0 - rel))  # full 3 pts at exact, 0 at >=100% off

    # Prompt fit. Wanted-ingredient hits are what the user actually asked for
    # ("maso nebo ryba"), so they carry a weight that DOMINATES the comfort
    # terms above (difficulty+popularity+reuse+calorie sum to ~12 worst case).
    if facets is not None:
        score += _WANTED_HIT_WEIGHT * wanted_matcher(facets).hits(recipe)
        tags = set(recipe.dietary_tags or [])
        score += 1.0 * len(facets.emphases & tags)
        if 'quick' in facets.styles and recipe.total_time and recipe.total_time <= 20:
            score += 1.0

    # Demand, season and the owner's tiebreak — see _DEMAND_WEIGHT.
    score += _demand_terms(recipe)

    # Ingredient reuse: prefer recipes that share canonical ingredients with
    # those already chosen for the plan, so the shopping list stays short. Mild
    # weight + cap so it nudges selection without overriding dietary/macro fit
    # or making the week monotone (the cuisine-variety penalty above counters
    # over-concentration).
    if used_canonicals:
        shared = len(_recipe_canonicals(recipe) & used_canonicals)
        score += min(shared * 0.6, 6.0)

    return score


# ---------------------------------------------------------------------------
# Pool selection (2026-09-29): N recipes per slot, no days
# ---------------------------------------------------------------------------

# One mapping, owned by the model: {slot: DietaryGoal count field}.
_POOL_COUNT_ATTRS = DietaryGoal.POOL_COUNT_FIELDS
_POOL_SLOT_ORDER = tuple(DietaryGoal.POOL_COUNT_FIELDS)


def pool_counts(goal: Any) -> Dict[str, int]:
    """{slot: requested count} read off a goal (or any namespace); 0 default.
    DietaryGoal.pool_counts() delegates here; this also serves simulation
    namespaces (SimpleNamespace goals)."""
    return {slot: int(getattr(goal, attr, 0) or 0) for slot, attr in _POOL_COUNT_ATTRS.items()}


def select_recipes_for_pool(
    goal: Any,
    *,
    status: str = CuratedRecipe.Status.PUBLISHED,
    facets: Optional[PromptFacets] = None,
    recently_served_ids: Optional[Set[int]] = None,
    skip_slots: Sequence[str] = (),
) -> Dict[str, Any]:
    """Greedy selection of `count` recipes for every slot in the pool.

    Returns {'meals': [{'slot', 'index', 'recipe'}], 'coverage': {'filled',
    'total'}, 'gaps': [{'slot', 'index', 'reason', 'required_tags',
    'unmatched_wanted'}]}. Positions that could not be filled are absent from
    `meals` and present in `gaps` (the caller fills them from the LLM).
    `skip_slots` positions are recorded as 'slot_skipped' gaps without
    consulting the corpus (used when facet extraction is suspect).
    Family dedupe is POOL-WIDE: lečo at lunch means no lečo at dinner either.

    Positions are FILLED index-major (breakfast 0, lunch 0, dinner 0, …, then
    index 1, …) so variety/family/ingredient-reuse penalties spread evenly
    across slots, and RETURNED slot-major (all breakfasts, then lunches, …),
    both `meals` and `gaps` sorted by (slot order, index).

    A relaxed pick (`family_relaxed`/`role_relaxed`) is filled AND recorded as
    a gap, and a position can carry two entries; count distinct (slot, index)
    per reason, never the raw length.
    """
    required_tags = required_tags_for_goal(goal)
    allergens = allergens_for_goal(goal)
    counts = pool_counts(goal)
    pool = published_pool(status)
    goal_seed = getattr(goal, 'pk', None) or getattr(goal, 'id', None) or 0
    used_recipe_ids: Set[int] = set()
    used_cuisines: List[str] = []
    used_canonicals: Set[str] = set()
    used_families: Set[str] = set()
    used_families_count: Counter = Counter()
    meals: List[Dict[str, Any]] = []
    gaps: List[Dict[str, Any]] = []
    filled = total = 0
    # Recipes the visitor picked before signup fill the pool first. Only ids
    # in `pool` (published rows) count, and the hard dietary gate still
    # applies; duplicates collapse because a placed pin is in used_recipe_ids.
    pool_by_id = {r.id: r for r in pool}
    pinned = [pool_by_id[pid] for pid in (getattr(goal, 'pinned_recipe_ids', None) or [])
              if pid in pool_by_id
              and required_tags.issubset(set(pool_by_id[pid].dietary_tags or []))
              and is_safe(pool_by_id[pid], allergens)]

    def record_gap(slot: str, index: int, reason: str) -> None:
        gap = {
            'slot': slot, 'index': index, 'reason': reason,
            'required_tags': sorted(required_tags),
            'unmatched_wanted': sorted(facets.wanted_ingredients) if facets else [],
        }
        gaps.append(gap)
        logger.info("Recipe pool corpus gap: %s", gap)

    for index in range(max(counts.values(), default=0)):
        for slot in _POOL_SLOT_ORDER:
            if index >= counts.get(slot, 0):
                continue
            total += 1
            if slot in skip_slots:
                record_gap(slot, index, 'slot_skipped')
                continue
            meal_type = _SLOT_TO_MEAL_TYPE.get(slot, slot)
            pin = next((r for r in pinned if r.id not in used_recipe_ids
                        and meal_type in (r.meal_types or [])), None)
            if pin is not None:
                meals.append({'slot': slot, 'index': index, 'recipe': pin})
                used_recipe_ids.add(pin.id)
                if pin.dish_family:
                    used_families.add(pin.dish_family)
                    used_families_count[pin.dish_family] += 1
                if pin.cuisine:
                    used_cuisines.append(pin.cuisine)
                used_canonicals |= _recipe_canonicals(pin)
                filled += 1
                continue
            # exclude_ids on every call: a recipe never repeats in the pool,
            # so score_recipe's -100 repeat branch never fires here.
            candidates = eligible_recipes_for_slot(
                slot, required_tags, pool=pool, facets=facets,
                exclude_ids=used_recipe_ids, exclude_families=used_families,
                allergens=allergens)
            if not candidates and used_families:
                candidates = eligible_recipes_for_slot(
                    slot, required_tags, pool=pool, facets=facets, exclude_ids=used_recipe_ids,
                    allergens=allergens)
                if candidates:
                    record_gap(slot, index, 'family_relaxed')
            if not candidates:
                # Role-relaxed fallback intentionally drops family dedupe too.
                candidates = eligible_recipes_for_slot(
                    slot, required_tags, pool=pool, facets=facets,
                    exclude_ids=used_recipe_ids, enforce_roles=False, allergens=allergens)
                if candidates:
                    record_gap(slot, index, 'role_relaxed')
                else:
                    record_gap(slot, index, 'no_eligible_recipes')
                    continue
            target = _SLOT_DEFAULT_KCAL.get(slot)
            scored = [(score_recipe(
                r, used_recipe_ids=used_recipe_ids, used_cuisines=used_cuisines,
                facets=facets, used_canonicals=used_canonicals,
                target_calories=target, recently_served_ids=recently_served_ids,
                used_families=used_families_count,
            ), r) for r in candidates]
            top = max(s for s, _ in scored)
            window = [r for s, r in scored if s >= top - _SAMPLING_WINDOW]
            rng = random.Random(f'{goal_seed}:{slot}:{index}')
            best = rng.choice(window)
            if (
                facets is not None and facets.wanted_ingredients
                and slot in _WANTED_FIT_SLOTS
                and wanted_matcher(facets).hits(best) == 0
            ):
                record_gap(slot, index, 'wanted_fit_below_threshold')
                continue
            meals.append({'slot': slot, 'index': index, 'recipe': best})
            if best.dish_family:
                used_families.add(best.dish_family)
                used_families_count[best.dish_family] += 1
            used_recipe_ids.add(best.id)
            if best.cuisine:
                used_cuisines.append(best.cuisine)
            used_canonicals |= _recipe_canonicals(best)
            filled += 1

    order = {slot: n for n, slot in enumerate(_POOL_SLOT_ORDER)}
    meals.sort(key=lambda m: (order[m['slot']], m['index']))
    gaps.sort(key=lambda g: (order[g['slot']], g['index']))

    return {'meals': meals, 'coverage': {'filled': filled, 'total': total}, 'gaps': gaps}


# ---------------------------------------------------------------------------
# Rendering: CuratedRecipe -> the meal-object shape the pipeline consumes
# ---------------------------------------------------------------------------

def _fmt_grams(value: Optional[float]) -> Optional[str]:
    if value is None:
        return None
    iv = int(round(value))
    return f"{iv}g"


def scale_recipe_to_meal(
    recipe: CuratedRecipe,
    *,
    factor: float = 1.0,
    portions: Optional[int] = None,
    side: Optional[Side] = None,
    table: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Render a CuratedRecipe into a meal object, scaling quantities/nutrition by
    `factor` (default 1.0 = base servings). `portions` overrides factor: serve
    that many of the recipe's base_servings portions (factor = portions/base),
    and the meal's `servings` reports the portions actually served. Ingredients
    keep their canonical / catalog_id so the shopping list stays coherent by
    construction. Source attribution is attached for the frontend credit line.

    `side` (a příloha row) is written INTO the meal: one more ingredient with
    `role: 'side'`, its nutrients added to the totals, and a `side` object for
    the card — so nothing downstream has to know sides exist. The side's
    nutrients come from `table` (the per-100 g nutrition table; loaded when
    not passed).

    `nutritional_info` is the TOTAL for `servings` portions and says so:
    `basis: 'total'`, `servings`, and `nutrition_source` ('computed' when the
    recipe's base_nutrition was computed from the table, else 'estimated')."""
    if portions is not None:
        factor = portions / max(int(recipe.base_servings or 1), 1)
    served = portions if portions is not None else recipe.base_servings
    ingredients: List[Dict[str, Any]] = []
    for ing in (recipe.ingredients or []):
        qty = ing.get('quantity')
        ingredients.append({
            'name': ing.get('name'),
            'quantity': (round(qty * factor, 2) if isinstance(qty, (int, float)) else qty),
            'unit': ing.get('unit'),
            'canonical': ing.get('canonical'),
            'catalog_id': ing.get('catalog_id'),
            'optional': bool(ing.get('optional', False)),
        })

    instructions = [
        s.get('text') if isinstance(s, dict) else str(s)
        for s in (recipe.instructions or [])
        if (s.get('text') if isinstance(s, dict) else s)
    ]

    base = recipe.base_nutrition or {}
    totals = {
        'calories': base.get('calories', 0) * factor if base.get('calories') else None,
        'protein': base.get('protein', 0) * factor if base.get('protein') is not None else None,
        'carbs': base.get('carbs', 0) * factor if base.get('carbs') is not None else None,
        'fat': base.get('fat', 0) * factor if base.get('fat') is not None else None,
    }
    if side is not None:
        side_portions = max(int(served or 1), 1)
        ingredients.append(side_ingredient(side, portions=side_portions))
        if table is None:
            table = nutrition_table()
        # Only onto what the main has: unknown + side is still unknown, never
        # the side's numbers posing as the whole dish (QA 2026-10-04).
        for key, add in side_nutrition(side, portions=side_portions, table=table).items():
            if totals[key] is not None:
                totals[key] += add
    nutritional_info = {
        'calories': int(round(totals['calories'])) if totals['calories'] else None,
        'protein': _fmt_grams(totals['protein']) if totals['protein'] is not None else None,
        'carbs': _fmt_grams(totals['carbs']) if totals['carbs'] is not None else None,
        'fat': _fmt_grams(totals['fat']) if totals['fat'] is not None else None,
        'basis': 'total',
        'servings': served,
        'nutrition_source': base.get('source') or 'estimated',
    }

    meal = {
        'name': recipe.name_cs,
        'servings': served,
        'description': recipe.description or '',
        'food_category': '',  # stock-image slug; left blank -> generic fallback
        'preparation_time': recipe.total_time or recipe.prep_time or None,
        'ingredients': ingredients,
        'instructions': instructions,
        'nutritional_info': nutritional_info,
        # --- grounding provenance (consumed by RecipePage attribution) ---
        'source': 'curated',
        'curated_recipe_id': recipe.id,
        'curated_recipe_slug': recipe.slug,
        'source_name': recipe.source_name,
        'source_url': recipe.source_url,
        'source_author': recipe.source_author or '',
    }
    if side is not None:
        meal['side'] = side_meta(side)
    return meal


def per_portion_calories(recipe: CuratedRecipe) -> Optional[float]:
    """Calories of ONE portion. base_nutrition is the whole-recipe total for
    base_servings portions, so anything user-facing or slot-fitting has to
    divide first — serving a 4-portion bake's 2150 kcal as a single lunch is
    the bug this exists to prevent."""
    calories = (recipe.base_nutrition or {}).get('calories')
    if not isinstance(calories, (int, float)) or calories <= 0:
        return None
    return calories / max(int(recipe.base_servings or 1), 1)


def portions_for_target(
    recipe: CuratedRecipe, target: Optional[float], side: Optional[Side] = None,
    table: Optional[Mapping[str, Any]] = None,
) -> int:
    """How many of the recipe's portions fill the slot's calorie target.
    Without a target (or usable nutrition) serve ONE portion — never the whole
    multi-serving pot (goal 133: 1709 kcal / 6 servings rendered as one
    dinner). Capped at base_servings: we never invent more food than the
    recipe makes. A `side` counts toward the per-portion figure, so attaching
    bread cannot overshoot the slot."""
    base = max(int(recipe.base_servings or 1), 1)
    per_portion = per_portion_calories(recipe)
    if not target or not per_portion:
        return 1
    if side is not None:
        if table is None:
            table = nutrition_table()
        per_portion += side_nutrition(side, portions=1, table=table)['calories']
    return max(1, min(base, int(round(target / per_portion))))


def render_curated_meal(
    recipe: CuratedRecipe,
    *,
    target_kcal: Optional[float],
    required_tags: Set[str],
    allergens: Iterable[str],
    table: Optional[Mapping[str, Any]] = None,
) -> tuple:
    """The ONE way a curated recipe becomes a plan meal: pick the příloha the
    diet allows, size the portions on main+side, render. Used by the meal
    pool, the replace swap, and refine preview/accept, so the card never differs
    from what accept writes. Returns (meal, gap_reason) where gap_reason is
    'side_unavailable' when the recipe wants a side and the diet forbids all
    of them (served bare — a corpus/diet gap worth counting), else None."""
    side = pick_side(recipe, required_tags, allergens=allergens)
    if side is not None and table is None:
        table = nutrition_table()  # only a side needs it; loaded once for both uses
    gap = 'side_unavailable' if (side is None and (recipe.side_options or [])) else None
    meal = scale_recipe_to_meal(
        recipe, portions=portions_for_target(recipe, target_kcal, side=side, table=table),
        side=side, table=table,
    )
    return meal, gap


# Per-slot calorie targets (roughly a 2000-kcal adult day). The meal pool
# uses these as the per-slot portion target for every curated meal. Without a
# target a recipe is served as exactly one base-portion — for piece-counted
# recipes that is a fraction of a meal (prod goal 134: 1/12 muffin batch =
# 16-kcal breakfast).
_SLOT_DEFAULT_KCAL: Dict[str, float] = {
    'breakfast': 450.0,
    'lunch': 650.0,
    'dinner': 550.0,
    'small_meal': 250.0,
    'snack': 250.0,
}
