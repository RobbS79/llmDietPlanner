"""
Free-text request -> how many meals, for how many people, and for whom (KAN-2325).

`prompt_facets` answers "what kind of food". This module answers "how much, and
for whom": "Dneska griluju a přijde pět lidí" is one barbecue for six, not six
dinners. Together they let one sentence replace the meal counters.

Division of labour: the LLM only reports what the sentence SAYS. Everything we
assume (default counts, "the host eats too") is decided here in plain code, so
it is testable and every assumption is listed in `guessed` for the UI to mark.

Allergies are never guessed and never silently dropped: a keyword scan backs up
the LLM, and anything we have no rule for is returned in `unhandled_allergies`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set

from diet_planner.services.meal_locator import POOL_SLOTS
from diet_planner.services.prompt_facets import (
    ENFORCEABLE_DIETARY_TAGS,
    _coerce_time_minutes,
    _default_generate,
    _extract_json_object,
    _strip_code_fence,
)
from diet_planner.services.restrictions import _ALLERGEN_VOCAB, _split_sentences

logger = logging.getLogger(__name__)

DEFAULT_DINNERS = 5
DEFAULT_PEOPLE = 2
DEFAULT_FAMILY_PEOPLE = 4
DEFAULT_MAX_MINUTES = 30
MAX_PER_SLOT = 14  # same ceiling as DietaryGoalCreateRequest
MAX_PEOPLE = 30

OCCASIONS = {'barbecue', 'party'}

_ALLERGY_WORDS = ('alergi', 'allerg', 'intoleran', 'celiak', 'coeliac', 'celiac')
_GLUTEN_WORDS = ('lepek', 'lepk', 'gluten', 'celiak', 'coeliac', 'celiac')
#: Reported when the text mentions an allergy but nothing says to what.
UNCLEAR_ALLERGY = 'unclear'


@dataclass
class DietNeed:
    tag: str
    people: Optional[int] = None  # None = everyone


@dataclass
class RequestReading:
    meals: Dict[str, int]
    people: int
    max_time_minutes: Optional[int] = None
    occasion: Optional[str] = None  # set = ONE meal made of several dishes
    diets: List[DietNeed] = field(default_factory=list)
    allergies: Set[str] = field(default_factory=set)
    unhandled_allergies: Set[str] = field(default_factory=set)
    # Which of 'meals' / 'people' / 'max_time_minutes' we assumed.
    guessed: Set[str] = field(default_factory=set)
    # False = the LLM gave nothing usable; the values above are defaults.
    understood: bool = True

    def to_dict(self) -> dict:
        return {
            'meals': dict(self.meals),
            'people': self.people,
            'max_time_minutes': self.max_time_minutes,
            'occasion': self.occasion,
            'diets': [{'tag': d.tag, 'people': d.people} for d in self.diets],
            'allergies': sorted(self.allergies),
            'unhandled_allergies': sorted(self.unhandled_allergies),
            'guessed': sorted(self.guessed),
            'understood': self.understood,
        }


_SYSTEM_PROMPT = (
    "You read a user's free-text request to a meal planner (Czech, Slovak or "
    "English) and report ONLY what it says. Never fill in a missing value: use "
    "null or []. Return ONLY a JSON object with these keys:\n"
    '  "meals": object with any of breakfast, lunch, dinner, small_meal, snack '
    "-> how many separate meals of that kind to cook; null when the number of "
    "meals is not stated. The number of PEOPLE is not the number of meals: "
    '"večeře pro 6 lidí" -> {"dinner": 1}; "3 večeře pro 6 lidí" -> '
    '{"dinner": 3}; "večeře na celý týden" -> {"dinner": 7}; "rychlé večeře '
    'pro 2" (plural, no count) -> null;\n'
    '  "meal_kinds": the kinds of meal mentioned, even without a number, from '
    "the same list;\n"
    '  "occasion": "barbecue" or "party" when the request is one shared event, '
    "else null;\n"
    '  "people": integer, how many people are stated, else null;\n'
    '  "people_are_guests": true ONLY when that number counts visitors and '
    'leaves out the host ("přijde pět lidí", "five friends are coming"); false '
    'when it is the whole group ("barbecue for 6 people", "je nás 5");\n'
    '  "family": true when they cook for a family, partner and children, or '
    "similar, without a head count;\n"
    '  "diets": array of {"tag": one of ' + ', '.join(sorted(ENFORCEABLE_DIETARY_TAGS)) + ', '
    '"people": how many of the group it applies to, null when it applies to '
    'everyone}. "jeden z nich je vegetarián" -> {"tag": "vegetarian", '
    '"people": 1};\n'
    '  "allergies": foods someone is allergic or intolerant to, in the user\'s '
    "own words, including ones you do not recognise;\n"
    '  "max_time_minutes": integer, only when a cooking time limit is stated, '
    "in minutes (one hour -> 60), else null.\n"
    "No prose, JSON only."
)


def _count(value, ceiling: int) -> Optional[int]:
    """Whole number from 1 to `ceiling` (larger values are capped), else None."""
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return min(number, ceiling) if number > 0 else None


def _diets(value, people: int) -> List[DietNeed]:
    needs: Dict[str, DietNeed] = {}
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        tag = str(item.get('tag') or '').strip().lower()
        if tag not in ENFORCEABLE_DIETARY_TAGS:
            continue
        who = _count(item.get('people'), MAX_PEOPLE)
        if who is not None and who >= people:
            who = None  # the whole group
        # Stated twice: keep the wider reading, so nobody's diet is lost.
        if tag in needs and needs[tag].people is None:
            who = None
        elif tag in needs and who is not None:
            who = max(who, needs[tag].people)
        needs[tag] = DietNeed(tag, who)
    return list(needs.values())


def _match_allergens(text: str) -> Set[str]:
    found = {name for needle, (name, _) in _ALLERGEN_VOCAB.items() if needle in text}
    if any(word in text for word in _GLUTEN_WORDS):
        found.add('gluten')
    return found


def _allergies(prompt: str, reported) -> tuple[Set[str], Set[str]]:
    """(allergens we have a rule for, everything else the user mentioned)."""
    known: Set[str] = set()
    unhandled: Set[str] = set()
    for item in reported if isinstance(reported, list) else []:
        text = str(item).strip().lower()
        if not text:
            continue
        matched = _match_allergens(text)
        known |= matched
        if not matched:
            unhandled.add(text)
    # Backstop: does not depend on the LLM having answered at all.
    mentioned = False
    for sentence in _split_sentences(prompt.lower()):
        if any(word in sentence for word in _ALLERGY_WORDS):
            mentioned = True
            known |= _match_allergens(sentence)
    if mentioned and not known and not unhandled:
        unhandled.add(UNCLEAR_ALLERGY)
    return known, unhandled


def build_reading(data: Optional[dict], prompt: str) -> RequestReading:
    """Pure: what the LLM reported + our defaults -> a complete reading."""
    understood = isinstance(data, dict)
    data = data if understood else {}
    guessed: Set[str] = set()

    occasion = str(data.get('occasion') or '').strip().lower()
    occasion = occasion if occasion in OCCASIONS else None

    people = _count(data.get('people'), MAX_PEOPLE)
    if people is None:
        people = DEFAULT_FAMILY_PEOPLE if data.get('family') is True else DEFAULT_PEOPLE
        guessed.add('people')
    elif data.get('people_are_guests') is True:
        people = min(people + 1, MAX_PEOPLE)  # the host eats too

    raw = data.get('meals') if isinstance(data.get('meals'), dict) else {}
    meals = {s: n for s in POOL_SLOTS if (n := _count(raw.get(s), MAX_PER_SLOT))}
    kinds = data.get('meal_kinds')
    kinds = [s for s in POOL_SLOTS if s in kinds] if isinstance(kinds, list) else []
    if occasion:
        # One event = one meal, whatever count the model attached to it.
        meals = {next(iter(meals), None) or (kinds[0] if kinds else 'dinner'): 1}
    elif not meals:
        meals = {slot: DEFAULT_DINNERS for slot in kinds or ['dinner']}
        guessed.add('meals')

    minutes = _coerce_time_minutes(data.get('max_time_minutes'))
    if minutes is None and not occasion:
        minutes = DEFAULT_MAX_MINUTES
        guessed.add('max_time_minutes')

    allergies, unhandled = _allergies(prompt, data.get('allergies'))
    return RequestReading(
        meals=meals, people=people, max_time_minutes=minutes, occasion=occasion,
        diets=_diets(data.get('diets'), people), allergies=allergies,
        unhandled_allergies=unhandled, guessed=guessed, understood=understood,
    )


def read_request(
    prompt: Optional[str],
    *,
    language: str = 'cs',
    generate: Optional[Callable[[str, str], str]] = None,
) -> RequestReading:
    """Read one request. Never raises: when the LLM fails, the defaults come
    back with `understood=False`, so the user can still correct them by hand."""
    text = (prompt or '').strip()
    if not text:
        return build_reading(None, '')
    data = None
    try:
        raw = (generate or _default_generate)(
            _SYSTEM_PROMPT, f"Language: {language}\nRequest: {text}")
        data = _extract_json_object(_strip_code_fence(raw))
    except Exception as exc:  # noqa: BLE001 - same never-raise contract as prompt_facets
        logger.warning("Reading the request failed, using defaults: %s", exc)
    if not (isinstance(data, dict) and data.keys() & {
            'meals', 'people', 'occasion', 'diets', 'allergies', 'max_time_minutes'}):
        data = None
    return build_reading(data, text)
