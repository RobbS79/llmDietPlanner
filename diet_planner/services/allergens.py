"""Which allergens a recipe contains, and which a goal must avoid (KAN-2325).

The shared recipe gate (`eligible_recipes_for_slot`) and the příloha picker
use this, so a plan, a swap, a refine and any fallback all block the same
recipes. Recognition is deliberately over-eager: a false alarm costs a recipe,
a miss can cost a hospital visit. Nothing here ever relaxes an allergy.

Allergen names are the request reader's: nuts, peanut, soy, sesame, egg, fish,
shellfish, gluten. Milk/lactose is NOT recognised (the reader reports it as
unhandled), because "dairy_free" tags already cover that diet.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, List, Set

ALLERGENS = ('nuts', 'peanut', 'soy', 'sesame', 'egg', 'fish', 'shellfish', 'gluten')

#: Czech names for the "Hlídáme: …" line, in ALLERGENS order.
LABELS_CS = {
    'nuts': 'ořechy', 'peanut': 'arašídy', 'soy': 'sója', 'sesame': 'sezam',
    'egg': 'vejce', 'fish': 'ryby', 'shellfish': 'korýši a měkkýši', 'gluten': 'lepek',
}

#: Canonical slugs (data/canonical_ingredients.yaml, "name" lowercased with
#: hyphens) that carry an allergen whatever the ingredient line calls them.
CANONICAL_ALLERGENS = {
    'cashews': {'nuts'}, 'almonds': {'nuts'}, 'almond-milk': {'nuts'},
    'almond-butter': {'nuts'}, 'almond-flour': {'nuts'}, 'pecans': {'nuts'},
    'walnuts': {'nuts'}, 'hazelnuts': {'nuts'}, 'pine-nuts': {'nuts'}, 'pesto': {'nuts'},
    'peanuts': {'peanut'}, 'peanut-butter': {'peanut'},
    'tofu': {'soy'}, 'tempeh': {'soy'}, 'soy-sauce': {'soy', 'gluten'},
    'hoisin-sauce': {'soy', 'gluten'},
    'sesame-seeds': {'sesame'}, 'tahini': {'sesame'}, 'hummus': {'sesame'},
    'sesame-oil': {'sesame'},
    'eggs': {'egg'}, 'egg-yolk': {'egg'}, 'egg-white': {'egg'}, 'mayonnaise': {'egg'},
    'tartar-sauce': {'egg'}, 'bread-dumpling': {'egg', 'gluten'},
    'salmon-fillet': {'fish'}, 'tuna-canned': {'fish'}, 'cod-fillet': {'fish'},
    'trout': {'fish'}, 'carp': {'fish'}, 'anchovies': {'fish'}, 'sardines-canned': {'fish'},
    'fish-sauce': {'fish'}, 'worcestershire-sauce': {'fish'},
    # Thai curry pastes are usually made with shrimp paste.
    'green-curry-paste': {'fish', 'shellfish'}, 'red-curry-paste': {'fish', 'shellfish'},
    'shrimp': {'shellfish'}, 'oyster-sauce': {'shellfish'},
    'plain-flour': {'gluten'}, 'whole-wheat-flour': {'gluten'}, 'spelt-flour': {'gluten'},
    'pasta': {'gluten'}, 'pasta-spaghetti': {'gluten'}, 'pasta-penne': {'gluten'},
    'pasta-cooked': {'gluten'}, 'bread-loaf': {'gluten'}, 'bread-roll': {'gluten'},
    'burger-buns': {'gluten'}, 'pita-bread': {'gluten'}, 'tortilla': {'gluten'},
    'breadcrumbs': {'gluten'}, 'panko-breadcrumbs': {'gluten'}, 'chinese-noodles': {'gluten'},
    'couscous': {'gluten'}, 'bulgur': {'gluten'}, 'semolina': {'gluten'}, 'beer': {'gluten'},
    'oats': {'gluten'}, 'oat-flour': {'gluten'},
}

#: Word starts (lowercase, no diacritics) in ingredient names and titles.
STEMS = {
    'nuts': ('orech', 'orisk', 'mandl', 'kesu', 'pistac', 'pekan', 'makadam', 'liskov',
             'liskoor', 'pinie', 'piniov', 'pesto', 'nutell', 'marcipan', 'pralin'),
    'peanut': ('arasid', 'bursk', 'burak'),
    'soy': ('soj', 'tofu', 'tempeh', 'edamame', 'miso', 'hoisin'),
    'sesame': ('sezam', 'tahin', 'hummus', 'humus', 'chalv', 'gomasio'),
    'egg': ('vejc', 'vajic', 'vajec', 'zloutek', 'zloutk', 'bilek', 'bilky', 'bilku',
            'majonez', 'tatarsk', 'tatark', 'briosk', 'knedl', 'piskot'),
    'fish': ('ryb', 'losos', 'tunak', 'tresk', 'pstruh', 'kapr', 'sardel', 'sardin',
             'ancov', 'makrel', 'worcest', 'candat', 'tilapi', 'halibut', 'kaviar'),
    'shellfish': ('krevet', 'garnat', 'humr', 'krab', 'musl', 'slavk', 'kalamar',
                  'chobotnic', 'ustric', 'surimi', 'langust', 'morske plody'),
    'gluten': ('psenic', 'mouk', 'strouhank', 'panko', 'testovin', 'spaget', 'penne',
               'fusill', 'lasagn', 'nudl', 'kuskus', 'couscous', 'bulgur', 'krupic',
               'krupk', 'jecn', 'jecm', 'zito', 'zitn', 'spald', 'pivo', 'piva', 'chleb',
               'rohlik', 'housk', 'baget', 'veka', 'veky', 'toust', 'tortill', 'pita',
               'naan', 'knedl', 'piskot', 'oves', 'seitan'),
}

#: Words that look like an allergen but are not: removed before matching.
_LOOK_ALIKES = re.compile(r'\bmuskatov\w*\s+oris\w*|\bryb[iy]z\w*')
#: An ingredient line with one of these is not a gluten source ("bezlepková
#: mouka", "rýžové nudle"). The gluten_free tag is still required on top.
_GLUTEN_FREE_WORDS = ('bezlepk', 'kukuric', 'ryzov', 'cizrn', 'bramborovy skrob', 'mandlov',
                      'kokosov', 'pohank', 'quinoa')

_PROFILE_ALLERGENS = {'nuts': 'nuts', 'eggs': 'egg', 'fish': 'fish', 'soy': 'soy',
                      'gluten': 'gluten'}


def _widen(found: Set[str]) -> Set[str]:
    """Peanuts are legumes, but people with a nut allergy are told to avoid
    them too: anything with peanuts also counts as nuts (QA 2026-12-30, a
    peanut-sauce bowl reached a nut-allergy plan)."""
    if 'peanut' in found:
        found.add('nuts')
    return found


def _plain(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', str(text or '').lower())
                   if not unicodedata.combining(c))


def text_allergens(text: str) -> Set[str]:
    """Allergens named in a piece of text (an ingredient line, a title)."""
    plain = _LOOK_ALIKES.sub(' ', _plain(text))
    found = {name for name, stems in STEMS.items()
             if any(re.search(r'\b' + re.escape(stem), plain) for stem in stems)}
    if 'gluten' in found and any(word in plain for word in _GLUTEN_FREE_WORDS):
        found.discard('gluten')
    return _widen(found)


def ingredient_allergens(ingredient: Any) -> Set[str]:
    if isinstance(ingredient, dict):
        canonical = str(ingredient.get('canonical') or '').strip().lower().replace(' ', '-')
        name = ingredient.get('name') or ingredient.get('display_name') or ''
        found = set(CANONICAL_ALLERGENS.get(canonical, ()))
        if 'gluten' in found and any(w in _plain(name) for w in _GLUTEN_FREE_WORDS):
            found.discard('gluten')  # canonical "pasta" covers "bezlepkové těstoviny"
        return _widen(found | text_allergens(name))
    return text_allergens(str(ingredient or ''))


def _ingredients_allergens(ingredients: Iterable[Any]) -> Set[str]:
    found: Set[str] = set()
    for item in ingredients or []:
        found |= ingredient_allergens(item)
    return found


def recipe_allergens(recipe: Any) -> Set[str]:
    """A CuratedRecipe's allergens: every ingredient line plus its name."""
    name = getattr(recipe, 'name_cs', None) or getattr(recipe, 'title', None) or ''
    return _ingredients_allergens(getattr(recipe, 'ingredients', None)) | text_allergens(name)


def meal_allergens(meal: dict) -> Set[str]:
    """A rendered or Gemini-written meal dict's allergens."""
    if not isinstance(meal, dict):
        return set()
    return _ingredients_allergens(meal.get('ingredients')) | text_allergens(meal.get('name') or '')


def is_safe(recipe: Any, allergens: Iterable[str]) -> bool:
    """True when the recipe carries none of `allergens`. Gluten also needs the
    recipe to be tagged gluten_free, because wheat hides in many products."""
    allergens = set(allergens or ())
    if not allergens:
        return True
    if 'gluten' in allergens and 'gluten_free' not in (getattr(recipe, 'dietary_tags', None) or []):
        return False
    return not (recipe_allergens(recipe) & allergens)


def allergens_for_goal(goal: Any) -> Set[str]:
    """What a goal must never be served: allergies in its prompt and restriction
    field (the request reader's keyword rules) plus the user's profile. Never
    raises: a missing piece contributes nothing."""
    from diet_planner.services.request_reader import allergens_in_text
    found: Set[str] = set()
    for text in (getattr(goal, 'prompt', None), getattr(goal, 'dietary_restrictions', None)):
        if text:
            found |= allergens_in_text(str(text))
    try:
        prefs = goal.user.profile.dietary_preferences or {}
    except AttributeError:
        prefs = {}
    listed = prefs.get('allergies') if isinstance(prefs, dict) else None
    if isinstance(listed, list):
        found |= {_PROFILE_ALLERGENS[a] for a in listed if a in _PROFILE_ALLERGENS}
    return found


def allergy_notes(allergens: Iterable[str], unhandled: Iterable[str]) -> List[str]:
    """The lines shown above a plan. Recognised allergies still ask the cook to
    check, because labels and our ingredient lists can be wrong."""
    from diet_planner.services.request_reader import UNCLEAR_ALLERGY
    notes: List[str] = []
    known = [LABELS_CS[a] for a in ALLERGENS if a in set(allergens or ())]
    if known:
        # EN: We watch for: nuts. Check the ingredients anyway.
        notes.append(f"Hlídáme: {', '.join(known)}. Přesto zkontroluj složení.")
    unhandled = set(unhandled or ())
    if UNCLEAR_ALLERGY in unhandled:
        # EN: We aren't sure what the allergy is to. Please check the ingredients of every recipe.
        notes.append('Nevíme jistě, na co je alergie. Zkontroluj prosím suroviny u každého receptu.')
    for food in sorted(unhandled - {UNCLEAR_ALLERGY}):
        # EN: We can't watch for an allergy to kiwi. Please check the ingredients of every recipe.
        notes.append(f'Alergii na {food} neumíme ohlídat. '
                     'Zkontroluj prosím suroviny u každého receptu.')
    return notes
