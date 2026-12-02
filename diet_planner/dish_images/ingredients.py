"""Ingredient reference photos: picked from the recipe's real ingredient list
(never LLM-guessed) and cached in a shared library, so "brambory" is
generated once and reused by every potato dish."""
from pathlib import Path

from django.utils.text import slugify

# Pantry basics that add nothing as a visual reference.
NON_VISUAL = ('sůl', 'pepř', 'voda', 'cukr', 'jíška', 'mouka', 'nové koření', 'bobkový list',
              'kmín', 'mletá paprika', 'sádlo', 'olej', 'ocet', 'prášek do pečiva')
MAX_REFS = 7


def visual_ingredients(recipe: dict) -> list:
    names = [i.get('name', '').strip() for i in recipe.get('ingredients') or [] if isinstance(i, dict)]
    keep = [n for n in names if n and not any(stop in n.lower() for stop in NON_VISUAL)]
    return keep[:MAX_REFS]


def ingredient_prompt(name: str) -> str:
    return (f'Product reference photo of the raw grocery ingredient "{name}" (Czech name) exactly as '
            'bought in a Czech supermarket, uncooked, a typical amount for one recipe, centered on a pure '
            'white seamless background, soft even studio light, no packaging text, no labels, no props.')


def ensure_refs(names, *, gen, library_dir: Path) -> list:
    library_dir = Path(library_dir)
    library_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in names:
        path = library_dir / f'{slugify(name) or "ingredient"}.png'
        if not path.exists():
            path.write_bytes(gen.ingredient_image(ingredient_prompt(name)).data)
        paths.append(path)
    return paths
