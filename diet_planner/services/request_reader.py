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
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set

from diet_planner.services.allergens import allergy_notes
from diet_planner.services.meal_locator import POOL_SLOTS
from diet_planner.services.shopping_compose import PEOPLE_MAX, people_note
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
MAX_PEOPLE = PEOPLE_MAX  # one limit for the reading, the plan and the list

# Three kinds of meal, inferred and never asked (product decision 2026-12-27):
#   normal  - one main (+ its side) per meal, for several meals
#   courses - one meal served as courses, each course for everyone
#   table   - one meal of several dishes that everyone shares
# plus `unsupported`: requests we honestly say we can't do yet.
KINDS = ('normal', 'courses', 'table', 'unsupported')
TABLE_STYLES = ('grill', 'small_plates')
COURSE_ORDER = ('starter', 'soup', 'main', 'dessert')
DEFAULT_COURSES = ['soup', 'main', 'dessert']
DEFAULT_SMALL_PLATES = 6
MAX_DISHES = 12
UNSUPPORTED_REASONS = ('tabletop', 'baking')

# Matched without diacritics. "nesmí" / "nemůže" + a food is a medical
# warning ("dcera nesmí ořechy"), unlike a plain dislike ("bez ryb").
_ALLERGY_WORDS = ('alergi', 'allerg', 'intoleran', 'celiak', 'coeliac', 'celiac',
                  'nesmi', 'nesmej', 'nemuz', 'nemohou')
#: Word stems the shared vocabulary misses: "sóju", "sójou" do not start with "sója".
_EXTRA_ALLERGENS = {'soj': 'soy'}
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
    kind: str = 'normal'
    # The visitor's own word for a courses/table/unsupported request, used as
    # the title ("Grilovačka", "Tapas", "Nedělní oběd"); None for normal meals.
    label: Optional[str] = None
    table_style: Optional[str] = None
    # Shared-table dish count, when stated or guessed (small plates); None =
    # the plan builder decides (a barbecue's mains + sides).
    dishes: Optional[int] = None
    courses: List[str] = field(default_factory=list)
    # People = stated guests + the host ("pro 6, i s tebou").
    host_included: bool = False
    #: The number asked for when it was over MAX_PEOPLE (we say so), else None.
    people_asked: Optional[int] = None
    unsupported_reason: Optional[str] = None
    diets: List[DietNeed] = field(default_factory=list)
    allergies: Set[str] = field(default_factory=set)
    unhandled_allergies: Set[str] = field(default_factory=set)
    # Which of 'meals' / 'people' / 'max_time_minutes' / 'dishes' / 'courses' we assumed.
    guessed: Set[str] = field(default_factory=set)
    # False = the LLM gave nothing usable; the values above are defaults.
    understood: bool = True

    def unsupported_message(self) -> Optional[str]:
        """Czech text shown instead of a plan, or None when we can do it."""
        if self.kind != 'unsupported':
            return None
        if not self.label:
            return 'Tohle zatím neumíme.'  # EN: We can't do this yet.
        if self.unsupported_reason == 'tabletop':
            # EN: We can't do raclette yet. We can suggest salads and sides for it.
            return f'{self.label} zatím neumíme. Můžeme k němu navrhnout saláty a přílohy.'
        return f'{self.label} zatím neumíme.'  # EN: We can't do <label> yet.

    def to_dict(self) -> dict:
        return {
            'kind': self.kind,
            'label': self.label,
            'table_style': self.table_style,
            'dishes': self.dishes,
            'courses': list(self.courses),
            'host_included': self.host_included,
            'people_asked': self.people_asked,
            'people_note': people_note(self.people_asked),
            'unsupported_reason': self.unsupported_reason,
            'unsupported_message': self.unsupported_message(),
            'meals': dict(self.meals),
            'people': self.people,
            'max_time_minutes': self.max_time_minutes,
            'diets': [{'tag': d.tag, 'people': d.people} for d in self.diets],
            'allergies': sorted(self.allergies),
            'unhandled_allergies': sorted(self.unhandled_allergies),
            'allergy_notes': allergy_notes(self.allergies, self.unhandled_allergies),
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
    '  "kind": one of normal, courses, table, unsupported. "table" = ONE shared '
    "meal where everyone takes from several dishes: grilovačka/barbecue, tapas, "
    "oslava/party, raut, pohoštění, piknik, chlebíčky pro hosty. \"courses\" = "
    'ONE meal served in courses: "nedělní oběd", "slavnostní večeře", or named '
    'courses (polévka, hlavní jídlo, dezert). "unsupported" = food the guests '
    "cook at the table (raclette, fondue) or batch baking (vánoční cukroví, "
    'perníčky). "normal" = everything else, including several ordinary meals;\n'
    '  "label": for courses, table or unsupported: the occasion in the user\'s own '
    'words as a short Czech noun in the nominative ("Grilovačka", "Tapas", '
    '"Nedělní oběd", "Raclette", "Cukroví"), else null;\n'
    '  "table_style": for a table: "grill" for grilling, "small_plates" for tapas, '
    'chuťovky, jednohubky, raut, "něco na zub"; else null;\n'
    '  "dishes": integer, how many different dishes are stated for a table, else null;\n'
    '  "courses": for courses, the courses named, from starter, soup, main, '
    "dessert; null when none are named;\n"
    '  "unsupported_reason": "tabletop" for raclette/fondue, "baking" for cukroví, '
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
    "own words, including ones you do not recognise. Only when the request "
    "says allergy, intolerance or coeliac disease (alergie, alergický, "
    'intolerance, celiakie) or that someone must not or cannot eat a food '
    '("dcera nesmí ořechy", "nemůže mléko"): those count, report the food. A '
    'food the user simply does not want ("bez ryb", "žádné houby ani ryby", '
    '"nic pálivého", "děti nejedí zeleninu") is NOT an allergy;\n'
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


def _label(value) -> Optional[str]:
    text = ' '.join(str(value or '').split())[:40]
    return text[:1].upper() + text[1:] if text else None


def _plain(text: str) -> str:
    """Lowercase without diacritics: people type "orechy" for "ořechy"."""
    return ''.join(c for c in unicodedata.normalize('NFKD', text.lower())
                   if not unicodedata.combining(c))


def _match_allergens(text: str) -> Set[str]:
    text = _plain(text)
    # Needles match at the START of a word: "nut" must not match "minut".
    # Gluten words stay substrings, so "bezlepkové" still counts.
    found = {name for needle, (name, _) in _ALLERGEN_VOCAB.items()
             if re.search(r'\b' + re.escape(_plain(needle)), text)}
    found |= {name for stem, name in _EXTRA_ALLERGENS.items()
              if re.search(r'\b' + stem, text)}
    if any(_plain(word) in text for word in _GLUTEN_WORDS):
        found.add('gluten')
    return found


def _allergies(prompt: str, reported, understood: bool) -> tuple[Set[str], Set[str]]:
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
        if any(word in _plain(sentence) for word in _ALLERGY_WORDS):
            mentioned = True
            known |= _match_allergens(sentence)
    # Without the LLM we cannot tell whether the keywords caught everything
    # ("ořechy a kiwi" -> nuts only), so the user is always told to check.
    if mentioned and (not understood or (not known and not unhandled)):
        unhandled.add(UNCLEAR_ALLERGY)
    return known, unhandled


def allergens_in_text(text: str) -> Set[str]:
    """The keyword backstop alone: recognised allergens a text mentions as an
    allergy ("alergie na ořechy", "dcera nesmí ořechy"). No LLM involved."""
    known, _ = _allergies(text or '', None, True)
    return known


def build_reading(data: Optional[dict], prompt: str) -> RequestReading:
    """Pure: what the LLM reported + our defaults -> a complete reading."""
    understood = isinstance(data, dict)
    data = data if understood else {}
    guessed: Set[str] = set()

    kind = str(data.get('kind') or '').strip().lower()
    kind = kind if kind in KINDS else 'normal'
    one_meal = kind in ('courses', 'table')
    label = _label(data.get('label')) if kind != 'normal' else None

    asked = _count(data.get('people'), 10_000)
    people = min(asked, MAX_PEOPLE) if asked else None
    if people is None:
        people = DEFAULT_FAMILY_PEOPLE if data.get('family') is True else DEFAULT_PEOPLE
        guessed.add('people')
    host_included = False
    if 'people' not in guessed and data.get('people_are_guests') is True:
        asked += 1  # the host eats too
        people = min(asked, MAX_PEOPLE)
        host_included = True

    raw = data.get('meals') if isinstance(data.get('meals'), dict) else {}
    meals = {s: n for s in POOL_SLOTS if (n := _count(raw.get(s), MAX_PER_SLOT))}
    kinds = data.get('meal_kinds')
    kinds = [s for s in POOL_SLOTS if s in kinds] if isinstance(kinds, list) else []
    if kind == 'unsupported':
        meals = {}
    elif one_meal:
        # One event = one meal, whatever count the model attached to it.
        meals = {next(iter(meals), None) or (kinds[0] if kinds else 'dinner'): 1}
    elif not meals:
        meals = {slot: DEFAULT_DINNERS for slot in kinds or ['dinner']}
        guessed.add('meals')

    minutes = _coerce_time_minutes(data.get('max_time_minutes'))
    if minutes is None and kind == 'normal':
        minutes = DEFAULT_MAX_MINUTES
        guessed.add('max_time_minutes')

    table_style = dishes = None
    courses: List[str] = []
    if kind == 'table':
        style = str(data.get('table_style') or '').strip().lower()
        table_style = style if style in TABLE_STYLES else None
        dishes = _count(data.get('dishes'), MAX_DISHES)
        if dishes is None and table_style == 'small_plates':
            dishes = DEFAULT_SMALL_PLATES
            guessed.add('dishes')
    elif kind == 'courses':
        named = data.get('courses') if isinstance(data.get('courses'), list) else []
        named = {str(c).strip().lower() for c in named}
        courses = [c for c in COURSE_ORDER if c in named]
        if not courses:
            courses = list(DEFAULT_COURSES)
            guessed.add('courses')
    reason = str(data.get('unsupported_reason') or '').strip().lower()
    reason = reason if kind == 'unsupported' and reason in UNSUPPORTED_REASONS else None
    if kind == 'unsupported':
        guessed = set()  # nothing to show or edit

    allergies, unhandled = _allergies(prompt, data.get('allergies'), understood)
    return RequestReading(
        meals=meals, people=people, max_time_minutes=minutes, kind=kind, label=label,
        table_style=table_style, dishes=dishes, courses=courses,
        host_included=host_included, unsupported_reason=reason,
        people_asked=asked if asked and asked > MAX_PEOPLE else None,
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
            'meals', 'people', 'kind', 'diets', 'allergies', 'max_time_minutes'}):
        data = None
    return build_reading(data, text)


_GUESSABLE = ('meals', 'people', 'max_time_minutes', 'dishes', 'courses')


def reading_from_client(prompt: Optional[str], data) -> RequestReading:
    """The reading the browser sends back after the visitor edited the chips.

    Untrusted: every value is checked and capped the same way the LLM's answer
    is. Allergies can be ADDED but never removed: the sentence is re-read with
    the keyword rules (no LLM) and whatever it names stays, so a stale or
    tampered chip list cannot relax an allergy."""
    from diet_planner.services.allergens import ALLERGENS
    data = data if isinstance(data, dict) else {}
    text = (prompt or '').strip()

    kind = str(data.get('kind') or '').strip().lower()
    kind = kind if kind in KINDS else 'normal'
    asked = _count(data.get('people'), 10_000)
    people = min(asked, MAX_PEOPLE) if asked else DEFAULT_PEOPLE

    raw = data.get('meals') if isinstance(data.get('meals'), dict) else {}
    meals = {s: n for s in POOL_SLOTS if (n := _count(raw.get(s), MAX_PER_SLOT))}
    if kind in ('courses', 'table'):
        meals = {next(iter(meals), 'dinner'): 1}
    elif kind == 'unsupported':
        meals = {}
    elif not meals:
        meals = {'dinner': 1}

    minutes = _coerce_time_minutes(data.get('max_time_minutes'))
    style = str(data.get('table_style') or '').strip().lower()
    named = data.get('courses') if isinstance(data.get('courses'), list) else []
    named = {str(c).strip().lower() for c in named}
    reason = str(data.get('unsupported_reason') or '').strip().lower()

    sent = data.get('allergies') if isinstance(data.get('allergies'), list) else []
    known, unhandled = _allergies(text, None, True)
    known |= {str(a) for a in sent if str(a) in ALLERGENS}
    extra = data.get('unhandled_allergies') if isinstance(data.get('unhandled_allergies'), list) else []
    unhandled |= {a.strip().lower() for a in extra if isinstance(a, str) and 0 < len(a.strip()) <= 40}

    guessed = data.get('guessed') if isinstance(data.get('guessed'), list) else []
    return RequestReading(
        meals=meals, people=people, max_time_minutes=minutes, kind=kind,
        label=_label(data.get('label')) if kind != 'normal' else None,
        table_style=style if kind == 'table' and style in TABLE_STYLES else None,
        dishes=_count(data.get('dishes'), MAX_DISHES) if kind == 'table' else None,
        courses=[c for c in COURSE_ORDER if c in named] if kind == 'courses' else [],
        host_included=data.get('host_included') is True,
        people_asked=asked if asked and asked > MAX_PEOPLE else None,
        unsupported_reason=reason if kind == 'unsupported' and reason in UNSUPPORTED_REASONS else None,
        diets=_diets(data.get('diets'), people), allergies=known, unhandled_allergies=unhandled,
        guessed={g for g in guessed if g in _GUESSABLE},
        understood=data.get('understood') is not False,
    )
