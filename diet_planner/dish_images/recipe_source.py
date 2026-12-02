"""Load a public recipe by slug: local DB first, else the prod public API
(the dev droplet's DB holds almost no public recipes; prod is the truth)."""
import requests
from django.conf import settings

from diet_planner.models import Recipe

DEFAULT_API = 'https://uvarto.eu/api/recipes/public/'
MAX_PAGES = 20


def _as_dict(recipe) -> dict:
    return {'slug': recipe.slug, 'name': recipe.name, 'description': recipe.description or '',
            'ingredients': list(recipe.ingredients or [])}


def load_recipe(slug: str, *, session=requests) -> dict:
    row = Recipe.objects.filter(is_public=True, slug=slug).order_by('-created_at').first()
    if row and row.ingredients:
        return _as_dict(row)
    api = getattr(settings, 'DISH_IMAGE_RECIPE_API', DEFAULT_API).rstrip('/') + '/'
    for page in range(1, MAX_PAGES + 1):
        resp = session.get(api, params={'page': page}, timeout=20)
        resp.raise_for_status()
        data = resp.json().get('data', {})
        for item in data.get('results', []):
            if item.get('slug') == slug:
                detail = session.get(f'{api}{item["id"]}/', timeout=20)
                detail.raise_for_status()
                d = detail.json()
                d = d.get('data', d)
                return {'slug': slug, 'name': d['name'], 'description': d.get('description') or '',
                        'ingredients': d.get('ingredients') or []}
        if not data.get('has_next'):
            break
    raise LookupError(f'public recipe {slug!r} not found locally or at {api}')
