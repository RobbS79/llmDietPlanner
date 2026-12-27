"""Reading -> plan whose meals hold a LIST of dishes (KAN-2325 step 1).

Product decision 2026-12-27 (Robert), starting amounts to check with real cooks:
  normal    one main + its side per meal. Someone on a diet the others are not
            on (one vegetarian) gets their own main; the others keep theirs and
            the side is shared, so the cook does not make two whole meals.
  barbecue  2 meat or fish mains sharing the meat-eaters' portions, 1 main per
            diet group (vegetarian for 1), 2 sides or salads for everyone.
Tapas, courses and the unsupported kinds come in step 3: `not_yet` plans.

Every dish of every meal passes the same hard gate as the rest of the app
(`eligible_recipes_for_slot`: diet tags, allergens, time). A "nearest" pick
only ever relaxes what KIND of dish it is (barbecue food), never a diet or an
allergy; when nothing safe is left the meal stays empty and a note says so.

Each meal dict keeps the main dish at the top level (rendered with its side),
exactly like a pre-dishes meal, so every existing reader keeps working; the
full list is in `meal['dishes']` (read it with meal_locator.meal_dishes).
"""
from __future__ import annotations

import random
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set

from diet_planner.services.allergens import LABELS_CS, ALLERGENS, allergy_notes, is_safe
from diet_planner.services.meal_locator import POOL_SLOTS
from diet_planner.services.priloha import SIDES, Side, pick_side, side_ingredient
from diet_planner.services.prompt_facets import PromptFacets
from diet_planner.services.recipe_retrieval import (
    _SLOT_DEFAULT_KCAL, eligible_recipes_for_slot, portions_for_target, published_pool,
    render_curated_meal, scale_recipe_to_meal, score_recipe,
)
from diet_planner.services.request_reader import RequestReading
from diet_planner.services.shopping_compose import people_note

#: Within this many points of the best score, the pick is seeded-random, so a
#: second plan for the same sentence is not identical (same idea as the pool).
_WINDOW = 3.0
_MAIN_ROLES = {'main', 'supper', ''}

#: Names (no diacritics) of food people put on a barbecue. Narrow on purpose:
#: "Kuře na paprice" is a fine dinner and wrong at a grilovačka.
_GRILL = re.compile(r'\b(gril|spiz|steak|burger|bbq|barbecue|halloumi|opekan)')
_NOT_GRILL = re.compile(r'\b(polevk|zelnack|cesneck|gulas)|na panvi|z panve')
#: A salad or potato side, for rows the dish-role pass has not tagged yet.
_SIDE_NAME = re.compile(r'\b(salat|coleslaw|tzatziki)|^(pecene )?brambor(y|ove klinky)\b')
_NOT_SIDE = re.compile(r'\b(polevk|gulas|placky|halusky|knedl)')
#: What people bring to a grilovačka next to the grill: salads, potatoes,
#: vegetables, bread, dips. Not a sauce or rice, even when tagged "side".
_BBQ_SIDE = re.compile(r'\b(salat|coleslaw|tzatziki|brambor|zelenin|kukuric|baget|chleb|dip|hummus)')
_NOT_BBQ_SIDE = re.compile(r'\b(omack|ryze|polevk|kase|pyre)')

_DIET_CS = {'vegetarian': 'vegetariánské', 'vegan': 'veganské', 'gluten_free': 'bezlepkové',
            'dairy_free': 'bezmléčné', 'high_protein': 'bílkovinové', 'low_carb': 'nízkosacharidové'}


@dataclass
class PlanDraft:
    meals: List[Dict[str, Any]] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    not_yet: bool = False  # tapas / courses / unsupported: later steps


def _plain(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', str(text or '').lower())
                   if not unicodedata.combining(c))


def _is_grill(recipe) -> bool:
    name = _plain(recipe.name_cs)
    return bool(_GRILL.search(name)) and not _NOT_GRILL.search(name)


def _is_side(recipe) -> bool:
    if recipe.dish_role == 'side':
        return True
    name = _plain(recipe.name_cs)
    return recipe.dish_role == '' and bool(_SIDE_NAME.search(name)) and not _NOT_SIDE.search(name)


def _is_bbq_side(recipe) -> bool:
    name = _plain(recipe.name_cs)
    return _is_side(recipe) and bool(_BBQ_SIDE.search(name)) and not _NOT_BBQ_SIDE.search(name)


def _plural_meals(n: int) -> str:
    return 'jídlo' if n == 1 else 'jídla' if 2 <= n <= 4 else 'jídel'


class _Picker:
    """Chooses recipes for one plan: no recipe or dish family twice."""

    def __init__(self, pool, *, allergens: Set[str], facets: Optional[PromptFacets], seed):
        self.pool, self.allergens, self.facets, self.seed = pool, allergens, facets, seed
        self.used_ids: Set[int] = set()
        self.used_families: Set[str] = set()
        self.used_cuisines: List[str] = []

    def candidates(self, slot: str, tags: Set[str], *, roles=None, keep=None):
        # enforce_roles=False: the builder chooses roles itself (a barbecue
        # side is a "side", which the slot table would never let carry dinner).
        found = eligible_recipes_for_slot(
            slot, tags, pool=self.pool, exclude_ids=self.used_ids, facets=self.facets,
            exclude_families=self.used_families, enforce_roles=False, allergens=self.allergens)
        if not found:  # a repeated family beats no dish; diets and allergens still hold
            found = eligible_recipes_for_slot(
                slot, tags, pool=self.pool, exclude_ids=self.used_ids, facets=self.facets,
                enforce_roles=False, allergens=self.allergens)
        found = [r for r in found if roles is None or (r.dish_role or '') in roles]
        if roles is _MAIN_ROLES:  # an untagged salad must not carry a meal
            found = [r for r in found if r.dish_role or not _is_side(r)]
        return [r for r in found if keep is None or keep(r)]

    def pick(self, found, key: str, bonus=None):
        if not found:
            return None
        scored = [(score_recipe(r, used_recipe_ids=self.used_ids, used_cuisines=self.used_cuisines,
                                facets=self.facets) + (bonus(r) if bonus else 0.0), r)
                  for r in found]
        top = max(s for s, _ in scored)
        window = sorted((r for s, r in scored if s >= top - _WINDOW), key=lambda r: r.id)
        chosen = random.Random(f'{self.seed}:{key}').choice(window)
        self.used_ids.add(chosen.id)
        if chosen.dish_family:
            self.used_families.add(chosen.dish_family)
        if chosen.cuisine:
            self.used_cuisines.append(chosen.cuisine)
        return chosen


def _recipe_dish(recipe, *, role: str, people: int, slot: str, side: Optional[Side] = None,
                 diet: Optional[str] = None, nearest: bool = False, per_person_kcal=True):
    target = _SLOT_DEFAULT_KCAL.get(slot) if per_person_kcal else None
    portions = portions_for_target(recipe, target, side=side)
    return {
        'role': role, 'recipe_id': recipe.id, 'name': recipe.name_cs, 'people': people,
        'dietary_tags': sorted(recipe.dietary_tags or []), 'diet': diet, 'nearest': nearest,
        # One person's portion; the dish is cooked for `people` of them.
        'meal': scale_recipe_to_meal(recipe, portions=portions),
    }


def _side_dish(side: Side, *, people: int, tags: Set[str]):
    return {'role': 'side', 'recipe_id': None, 'side_key': side.key, 'name': side.name_cs,
            'people': people, 'dietary_tags': sorted(tags), 'diet': None, 'nearest': False,
            'meal': side_ingredient(side, portions=1)}


def _split(people: int, parts: int) -> List[int]:
    """5 portions over 2 dishes -> [3, 2]."""
    parts = max(1, min(parts, people))
    return [people // parts + (1 if i < people % parts else 0) for i in range(parts)]


def _needs(reading: RequestReading):
    """(tags everyone needs, [(tag, people)] for part of the group)."""
    everyone = {d.tag for d in reading.diets if d.people is None or d.people >= reading.people}
    partial = [(d.tag, d.people) for d in reading.diets
               if d.people is not None and 0 < d.people < reading.people and d.tag not in everyone]
    return everyone, partial


def _top_meal(main_recipe, *, slot: str, index: int, tags: Set[str], allergens: Set[str],
              dishes: List[dict], kind: str, label: Optional[str]) -> Dict[str, Any]:
    if main_recipe is None:
        meal: Dict[str, Any] = {'name': None, 'curated_recipe_id': None}
    else:
        meal, _gap = render_curated_meal(main_recipe, target_kcal=_SLOT_DEFAULT_KCAL.get(slot),
                                         required_tags=tags, allergens=allergens)
        meal['source'] = 'curated'
    meal.update({'slot': slot, 'index': index, 'kind': kind, 'label': label, 'dishes': dishes})
    return meal


def _normal_meal(picker: _Picker, slot: str, index: int, reading, everyone, partial, notes):
    allergens = picker.allergens
    all_tags = everyone | {tag for tag, _ in partial}
    found = picker.candidates(slot, everyone, roles=_MAIN_ROLES)
    # "The others keep theirs": with one vegetarian at the table the group's
    # main is an ordinary (meat) one whenever the corpus has it; the
    # vegetarian gets their own dish below.
    special = {tag for tag, _ in partial}
    ordinary = [r for r in found if not (special & set(r.dietary_tags or []))]
    main = picker.pick(ordinary or found, f'{slot}:{index}:main')
    if main is None:
        return _top_meal(None, slot=slot, index=index, tags=everyone, allergens=allergens,
                         dishes=[], kind='normal', label=None)
    main_tags = set(main.dietary_tags or [])
    left_out = [(tag, n) for tag, n in partial if tag not in main_tags]
    shared = pick_side(main, all_tags if left_out else everyone, allergens=allergens)
    main_people = reading.people - sum(n for _, n in left_out)
    dishes = [_recipe_dish(main, role='main', people=main_people, slot=slot, side=shared)]
    for tag, n in left_out:
        def same_side(r):  # prefer a diet main eaten with the side already on the table
            return 5.0 if shared and shared.key in (r.side_options or []) else 0.0
        own = picker.pick(picker.candidates(slot, everyone | {tag}, roles=_MAIN_ROLES),
                          f'{slot}:{index}:{tag}', bonus=same_side)
        if own is None:
            notes.append(f'{_DIET_CS.get(tag, "Vhodné").capitalize()} jídlo pro {n} '
                         f'jsme nenašli. Radši nenavrhneme nic.')
            continue
        dishes.append(_recipe_dish(own, role='diet_main', people=n, slot=slot, side=shared,
                                   diet=tag))
    if shared is not None:
        dishes.append(_side_dish(shared, people=reading.people, tags=all_tags if left_out else everyone))
    return _top_meal(main, slot=slot, index=index, tags=everyone, allergens=allergens,
                     dishes=dishes, kind='normal', label=None)


def _barbecue(picker: _Picker, slot: str, reading, everyone, partial, notes):
    all_tags = everyone | {tag for tag, _ in partial}
    eaters = reading.people - sum(n for _, n in partial)
    dishes: List[dict] = []

    def grill_mains(tags, count, key, people_split, role, diet=None):
        found = picker.candidates(slot, tags, roles=_MAIN_ROLES, keep=_is_grill)
        if role == 'main' and 'vegetarian' not in tags and 'vegan' not in tags:
            meaty = [r for r in found if 'vegetarian' not in (r.dietary_tags or [])]
            found = meaty or found
        out = []
        for i, people in enumerate(people_split[:count]):
            chosen = picker.pick(found, f'{key}:{i}')
            nearest = False
            if chosen is None:  # nearest: any safe main, never a weaker diet/allergy
                chosen = picker.pick(picker.candidates(slot, tags, roles=_MAIN_ROLES), f'{key}:{i}:near')
                nearest = chosen is not None
            if chosen is None:
                continue
            found = [r for r in found if r.id != chosen.id]
            out.append(_recipe_dish(chosen, role=role, people=people, slot=slot, diet=diet,
                                    nearest=nearest, per_person_kcal=False))
        return out

    if eaters > 0:
        dishes += grill_mains(everyone, 2, 'grill', _split(eaters, 2), 'main')
    for tag, n in partial:
        own = grill_mains(everyone | {tag}, 1, f'grill:{tag}', [n], 'diet_main', diet=tag)
        if not own:
            notes.append(f'{_DIET_CS.get(tag, "Vhodné").capitalize()} jídlo pro {n} '
                         f'jsme nenašli. Radši nenavrhneme nic.')
        elif own[0]['nearest']:
            notes.append(f'{_DIET_CS.get(tag, "Vhodné").capitalize()} jídlo na gril jsme '
                         f'nenašli, {own[0]["name"]} je nejbližší.')
        dishes += own
    if any(d['nearest'] and d['role'] == 'main' for d in dishes):
        notes.append('Na gril jsme nenašli dost receptů, některá jídla jsou nejbližší.')
    # Two sides or salads everyone can eat (so every diet tag applies).
    sides = picker.candidates(slot, all_tags, keep=_is_bbq_side)
    for i in range(2):
        chosen = picker.pick(sides, f'side:{i}')
        if chosen is None:
            break
        sides = [r for r in sides if r.id != chosen.id]
        dishes.append(_recipe_dish(chosen, role='side', people=reading.people, slot=slot,
                                   per_person_kcal=False))
    if sum(1 for d in dishes if d['role'] == 'side') < 2:
        for key in ('brambory', 'chleb'):
            side = SIDES[key]
            if (side.breaks_tags & all_tags) or (side.allergens & picker.allergens):
                continue
            if sum(1 for d in dishes if d['role'] == 'side') >= 2:
                break
            dishes.append(_side_dish(side, people=reading.people, tags=all_tags))
    main = next((d for d in dishes if d['role'] == 'main'), None) or \
        next((d for d in dishes if d['role'] == 'diet_main'), None)
    main_recipe = next((r for r in picker.pool if main and r.id == main['recipe_id']), None)
    return _top_meal(main_recipe, slot=slot, index=0, tags=everyone, allergens=picker.allergens,
                     dishes=dishes, kind='table', label=reading.label or 'Grilovačka')


def build_plan(reading: RequestReading, *, pool=None, allergens: Iterable[str] = (),
               seed: Any = 0) -> PlanDraft:
    """The plan for one reading. `allergens` adds to the reading's own (for
    example from the user's profile); nothing can take one away."""
    notes: List[str] = []
    if reading.kind == 'unsupported' or (reading.kind == 'table' and reading.table_style != 'grill') \
            or reading.kind == 'courses':
        message = reading.unsupported_message() if reading.kind == 'unsupported' else None
        # EN: We can't do this kind of meal yet.
        return PlanDraft(notes=[message or 'Tenhle druh jídla zatím neumíme.'], not_yet=True)

    blocked = set(reading.allergies) | set(allergens or ())
    pool = published_pool() if pool is None else pool
    facets = PromptFacets(max_time_minutes=reading.max_time_minutes) if reading.max_time_minutes else None
    picker = _Picker(pool, allergens=blocked, facets=facets, seed=seed)
    everyone, partial = _needs(reading)

    meals: List[Dict[str, Any]] = []
    if reading.kind == 'table':
        slot = next(iter(reading.meals), 'dinner')
        meals.append(_barbecue(picker, slot, reading, everyone, partial, notes))
    else:
        for slot in POOL_SLOTS:
            for index in range(reading.meals.get(slot, 0)):
                meals.append(_normal_meal(picker, slot, index, reading, everyone, partial, notes))

    empty = sum(1 for m in meals if not m['dishes'])
    if empty:
        labels = [LABELS_CS[a] for a in ALLERGENS if a in blocked]
        if labels:
            # EN: For 1 meal we found no recipe without: nuts. We'd rather suggest nothing.
            notes.append(f'Na {empty} {_plural_meals(empty)} jsme nenašli recept bez: '
                         f'{", ".join(labels)}. Radši nenavrhneme nic.')
        else:
            notes.append(f'Na {empty} {_plural_meals(empty)} jsme nenašli vhodný recept.')
    notes = allergy_notes(reading.allergies | set(allergens or ()), reading.unhandled_allergies) \
        + ([people_note(reading.people_asked)] if reading.people_asked else []) + notes
    return PlanDraft(meals=meals, notes=list(dict.fromkeys(notes)))
