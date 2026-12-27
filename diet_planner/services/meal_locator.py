# diet_planner/services/meal_locator.py
"""Where a meal lives inside a DietaryPlan, for both plan shapes.

Pool plans (2026-09-29+): ``plan.meals`` is a flat list; every meal carries
``slot`` and ``index`` and the identifier ``<goal>:<slot>:<index>``.

Legacy day-grid plans: ``plan.days`` is a list of day dicts with dict slots
(breakfast/lunch/dinner) and list slots (small_meals/snacks); identifiers are
``<goal>:<day>:<type>:<index>`` (three-part ``<goal>:<day>:<type>`` for old
dict slots).

Every reader/writer of a plan meal — recipe detail, replace, refine, cooked
tracking, research jobs, the stale-cache repair command — goes through here so
the two contracts cannot drift apart again.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterator, List, Optional

POOL_SLOTS = ('breakfast', 'lunch', 'dinner', 'small_meal', 'snack')
MAIN_SLOTS = ('breakfast', 'lunch', 'dinner')
LIST_KEY_FOR_TYPE = {'small_meal': 'small_meals', 'snack': 'snacks'}


@dataclass(frozen=True)
class MealRef:
    """A parsed meal identifier: pool (day_number None) or legacy (day_number set)."""
    goal_id: int
    slot: str
    index: int
    day_number: Optional[int] = None

    @property
    def is_legacy(self) -> bool:
        return self.day_number is not None

    @property
    def identifier(self) -> str:
        """Canonical form. For pool refs this equals the parsed string. For
        legacy refs a 3-part id is rendered as 4 parts, so never use this as a
        DB lookup key for legacy rows — use the original string the caller
        received."""
        if self.is_legacy:
            return f'{self.goal_id}:{self.day_number}:{self.slot}:{self.index}'
        return pool_identifier(self.goal_id, self.slot, self.index)


def pool_identifier(goal_id: int, slot: str, index: int) -> str:
    """Build the pool identifier ``<goal>:<slot>:<index>``."""
    return f'{goal_id}:{slot}:{index}'


def _canonical_int(part: str, what: str) -> int:
    if not (part.isdecimal() and str(int(part)) == part):
        raise ValueError(f'{what} must be a canonical non-negative integer')
    return int(part)


def parse_meal_identifier(value: str) -> MealRef:
    """Parse either identifier shape. Raises ValueError when malformed."""
    parts = (value or '').split(':')
    if len(parts) < 3:
        raise ValueError('meal identifier needs at least three parts')
    goal_id = _canonical_int(parts[0], 'goal id')
    if parts[1].isdigit():
        # legacy: goal:day:type[:index]
        slot = parts[2]
        if slot not in POOL_SLOTS or len(parts) > 4:
            raise ValueError(f'unknown legacy slot {slot!r}')
        index = 0
        if len(parts) == 4 and parts[3] != '':
            index = _canonical_int(parts[3], 'legacy index')
        return MealRef(goal_id=goal_id, slot=slot, index=index,
                       day_number=_canonical_int(parts[1], 'legacy day'))
    slot = parts[1]
    if slot not in POOL_SLOTS or len(parts) != 3:
        raise ValueError(f'unknown pool slot {slot!r}')
    index = _canonical_int(parts[2], 'pool index')
    return MealRef(goal_id=goal_id, slot=slot, index=index)


def plan_meals_field(plan: Any) -> str:
    """Which JSON field holds this plan's meals ('meals' or 'days')."""
    return 'meals' if getattr(plan, 'meals', None) is not None else 'days'


def _legacy_day(plan: Any, day_number: int) -> Optional[dict]:
    for day in (getattr(plan, 'days', None) or []):
        if isinstance(day, dict) and day.get('day_number') == day_number:
            return day
    return None


def _pool_position(plan: Any, ref: MealRef) -> Optional[int]:
    """First (slot, index) match wins; the plan builder guarantees uniqueness."""
    for i, meal in enumerate(getattr(plan, 'meals', None) or []):
        if isinstance(meal, dict) and meal.get('slot') == ref.slot and meal.get('index') == ref.index:
            return i
    return None


def locate_meal(plan: Any, ref: MealRef) -> Optional[dict]:
    """The meal dict at `ref`, or None. A legacy ref never matches a pool plan
    and vice versa — the shapes are disjoint on purpose."""
    if ref.is_legacy:
        if getattr(plan, 'meals', None) is not None:
            return None
        day = _legacy_day(plan, ref.day_number)
        if day is None:
            return None
        list_key = LIST_KEY_FOR_TYPE.get(ref.slot)
        if list_key is None:
            meal = day.get(ref.slot)
            return meal if isinstance(meal, dict) else None
        items = day.get(list_key) or []
        if not isinstance(items, list) or not (0 <= ref.index < len(items)):
            return None
        meal = items[ref.index]
        return meal if isinstance(meal, dict) else None
    if getattr(plan, 'meals', None) is None:
        return None
    pos = _pool_position(plan, ref)
    return plan.meals[pos] if pos is not None else None


def set_meal(plan: Any, ref: MealRef, meal: dict) -> bool:
    """Write `meal` at `ref`. Returns False when the position does not exist
    (nothing is appended — a swap can only replace). Pool writes stamp
    slot/index/meal_identifier onto the meal so the invariant holds."""
    if ref.is_legacy:
        if getattr(plan, 'meals', None) is not None:
            return False
        day = _legacy_day(plan, ref.day_number)
        if day is None:
            return False
        list_key = LIST_KEY_FOR_TYPE.get(ref.slot)
        if list_key is None:
            if not isinstance(day.get(ref.slot), dict):
                return False
            day[ref.slot] = meal
            return True
        items = day.get(list_key) or []
        if not isinstance(items, list) or not (0 <= ref.index < len(items)):
            return False
        items[ref.index] = meal
        day[list_key] = items
        return True
    if getattr(plan, 'meals', None) is None:
        return False
    pos = _pool_position(plan, ref)
    if pos is None:
        return False
    meal['slot'] = ref.slot
    meal['index'] = ref.index
    meal['meal_identifier'] = ref.identifier
    plan.meals[pos] = meal
    return True


def iter_plan_meals(plan: Any) -> Iterator[dict]:
    """Every meal dict in the plan, in display order, whichever shape."""
    meals = getattr(plan, 'meals', None)
    if meals is not None:
        for m in meals:
            if isinstance(m, dict):
                yield m
        return
    for day in (getattr(plan, 'days', None) or []):
        if not isinstance(day, dict):
            continue
        for slot in MAIN_SLOTS:
            m = day.get(slot)
            if isinstance(m, dict):
                yield m
        for list_key in LIST_KEY_FOR_TYPE.values():
            for m in (day.get(list_key) or []):
                if isinstance(m, dict):
                    yield m


def meal_dishes(meal: Any) -> List[dict]:
    """The dishes of one meal (KAN-2325: a meal holds a LIST of dishes).

    New plans store `dishes`; every meal written before that IS one dish, so
    old plans keep working without a data migration. `people` None means
    "the plan's people" (the old one-number-per-plan world)."""
    if not isinstance(meal, dict):
        return []
    dishes = meal.get('dishes')
    if isinstance(dishes, list):
        return dishes
    return [{'role': 'main', 'recipe_id': meal.get('curated_recipe_id'),
             'name': meal.get('name'), 'people': None, 'meal': meal}]
