# File: llm_diet_planner_project/views.py
import json
import logging
import math
import re
from datetime import datetime, timezone, timedelta
from functools import lru_cache
from django.http import HttpResponse, HttpResponsePermanentRedirect, Http404
from django.urls import Resolver404, resolve
from django.shortcuts import redirect
from django.utils.html import escape
from django.utils.text import slugify
from django.conf import settings

logger = logging.getLogger(__name__)

PRERENDERED_ROUTES = {
    '/': 'index.html',
    '/login': 'login/index.html',
    '/pricing': 'pricing/index.html',
    '/o-nas': 'o-nas/index.html',
    '/jak-to-funguje': 'jak-to-funguje/index.html',
    '/privacy': 'privacy/index.html',
    '/terms': 'terms/index.html',
    '/forgot-password': 'forgot-password/index.html',
}

def _site_url():
    # Canonical/og:url host for SEO output. Not FRONTEND_URL: on prod that is the
    # DO default hostname, which told Google our recipes live there.
    return settings.PUBLIC_SITE_URL.rstrip('/')


def _get_index_template():
    for base_dir in [settings.STATIC_ROOT, settings.REACT_BUILD_DIR]:
        candidate = base_dir / "index.html"
        if candidate.exists():
            with open(candidate, 'r', encoding='utf-8') as f:
                return f.read()
    return None


def _replace_meta(html, title, description, canonical):
    html = re.sub(r'<title>.*?</title>', f'<title>{escape(title)}</title>', html)
    html = re.sub(r'<meta name="description" content="[^"]*" />', f'<meta name="description" content="{escape(description)}" />', html)
    html = re.sub(r'<link rel="canonical" href="[^"]*" />', f'<link rel="canonical" href="{canonical}" />', html)
    html = re.sub(r'<meta property="og:title" content="[^"]*" />', f'<meta property="og:title" content="{escape(title)}" />', html)
    html = re.sub(r'<meta property="og:description" content="[^"]*" />', f'<meta property="og:description" content="{escape(description)}" />', html)
    html = re.sub(r'<meta property="og:url" content="[^"]*" />', f'<meta property="og:url" content="{canonical}" />', html)
    html = re.sub(r'<meta name="twitter:title" content="[^"]*" />', f'<meta name="twitter:title" content="{escape(title)}" />', html)
    html = re.sub(r'<meta name="twitter:description" content="[^"]*" />', f'<meta name="twitter:description" content="{escape(description)}" />', html)
    return html


def health_check(request):
    return HttpResponse("OK", status=200)


def _ingredient_amount(ing: dict) -> str:
    """`0.25 l` / `špetka` / `` — quantity-less lines store None, never print it."""
    parts = (ing.get('quantity'), ing.get('unit'))
    return ' '.join(str(p) for p in parts if p not in (None, ''))


def _per_portion_nutrition(recipe):
    """Return [(key, czech_label, text)] of per-portion nutrition for SSR.

    Divides by servings only when the basis is known to be whole-recipe
    (explicit `basis == 'total'` or a curated-sourced recipe); unlabeled
    legacy values are shown as stored. Meta keys are never emitted.
    """
    info = recipe.nutritional_info or {}
    if not isinstance(info, dict):
        return []
    divide = info.get('basis') == 'total' or (
        'basis' not in info and bool(getattr(recipe, 'curated_recipe_slug', '')))
    servings = recipe.servings or 0
    spec = [('calories', 'Energie', 'kcal'), ('protein', 'Bílkoviny', 'g'),
            ('carbs', 'Sacharidy', 'g'), ('fat', 'Tuky', 'g')]
    rows = []
    for key, label, unit in spec:
        raw = info.get(key)
        if raw is None:
            continue
        m = re.search(r'-?\d+(?:\.\d+)?', str(raw).replace(' ', '').replace(',', '.'))
        if not m:
            continue
        val = float(m.group(0))
        if divide and servings > 0:
            val /= servings
        # Same rule as the frontend roundValue: kcal integer; macros integer at >=10 else 1 dp.
        # floor(x+0.5) rounds halves up like JS Math.round (Python round() is banker's).
        text = (str(math.floor(val + 0.5)) if key == 'calories' or val >= 10
                else f'{math.floor(val * 10 + 0.5) / 10:g}')
        rows.append((key, label, f'{text} {unit}'))
    return rows


def public_recipe_view(request, pk, slug=None):
    from diet_planner.models import Recipe
    try:
        recipe = Recipe.objects.get(pk=pk, is_public=True)
    except Recipe.DoesNotExist:
        raise Http404

    from diet_planner.services.public_recipes import canonical_map
    canonical_pk = canonical_map().get(recipe.pk, recipe.pk)
    if canonical_pk != recipe.pk:
        # Same recipe published again from another user's plan: one page per dish.
        return redirect(Recipe.objects.get(pk=canonical_pk).get_absolute_url(), permanent=True)

    if slug != recipe.slug:
        return redirect(recipe.get_absolute_url(), permanent=True)

    template = _get_index_template()
    if not template:
        raise Http404

    # Display-clean names: catalog-constrained generation caches internal
    # strings like `pappudia tofu (#2153)`; the brand / store-product id must
    # never reach the page or the JSON-LD. Shared with RecipeSerializer.
    from diet_planner.services.ingredient_display import display_ingredients
    display_ings = display_ingredients(recipe.ingredients)

    ingredients_html = ''
    for ing in display_ings:
        if isinstance(ing, dict):
            amount = _ingredient_amount(ing)
            name = escape(ing.get("name") or "")
            ingredients_html += f'<li>{name} — {escape(amount)}</li>' if amount else f'<li>{name}</li>'
        else:
            ingredients_html += f'<li>{escape(str(ing))}</li>'

    instructions_html = ''
    for step in (recipe.instructions or []):
        instructions_html += f'<li>{escape(step)}</li>'

    nutrition_rows = _per_portion_nutrition(recipe)
    nutrition_html = ''.join(
        f'<dt>{escape(label)}</dt><dd>{escape(text)}</dd>'
        for _key, label, text in nutrition_rows
    )

    from diet_planner.food_categories import DEFAULT_CATEGORY, FOOD_CATEGORIES
    from diet_planner.food_images import dish_image_url, has_dish_image
    # Same picture the API (and so the React hero + its JSON-LD) uses.
    if has_dish_image(recipe.slug):
        img_url = dish_image_url(recipe.slug)
    else:
        img_category = recipe.food_category if recipe.food_category in FOOD_CATEGORIES else DEFAULT_CATEGORY
        img_url = f'/static/food-images/{img_category}.webp'

    schema_ld = {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "name": recipe.name,
        "description": recipe.description or "",
        "image": f"{_site_url()}{img_url}",
        "recipeIngredient": [
            f"{_ingredient_amount(ing)} {ing.get('name') or ''}".strip()
            if isinstance(ing, dict) else str(ing)
            for ing in display_ings
        ],
        "recipeInstructions": [
            {"@type": "HowToStep", "position": i + 1, "text": step}
            for i, step in enumerate(recipe.instructions or [])
        ],
    }
    if recipe.preparation_time:
        schema_ld["prepTime"] = f"PT{recipe.preparation_time}M"
    if recipe.cooking_time:
        schema_ld["cookTime"] = f"PT{recipe.cooking_time}M"
    if recipe.servings:
        schema_ld["recipeYield"] = str(recipe.servings)
    if nutrition_rows:
        ld_keys = {'calories': 'calories', 'protein': 'proteinContent',
                   'carbs': 'carbohydrateContent', 'fat': 'fatContent'}
        schema_ld["nutrition"] = {"@type": "NutritionInformation"}
        for key, _label, text in nutrition_rows:
            schema_ld["nutrition"][ld_keys[key]] = text

    # CTA copy (EN): "Want more recipes like this, with a shopping list?" /
    # "Say how many lunches and dinners you want and Uvařto picks the recipes; for each you'll see what is on sale this week."
    recipe_html = f'''<div style="max-width:56rem;margin:0 auto;padding:3rem 1.5rem;background:#F7F3EC;color:#241E1A;">
<nav style="margin-bottom:2rem;font-size:0.875rem;"><a href="/recepty/" style="color:#2E6B43;">Recepty</a> / <span>{escape(recipe.name)}</span></nav>
<div style="position:relative;height:20rem;border-radius:1.5rem;overflow:hidden;margin-bottom:2rem;">
<img src="{img_url}" alt="{escape(recipe.name)}" style="width:100%;height:100%;object-fit:cover;" loading="lazy" onerror="this.parentElement.style.display='none'" />
</div>
<h1 style="font-size:2.5rem;font-weight:900;">{escape(recipe.name)}</h1>
{f'<p style="color:#5E564C;margin-top:0.5rem;font-style:italic;">{escape(recipe.description)}</p>' if recipe.description else ''}
<div style="display:flex;gap:1.5rem;margin-top:1rem;font-size:0.75rem;color:#5E564C;">
{f'<span>Priprava: {recipe.preparation_time} min</span>' if recipe.preparation_time else ''}
{f'<span>Vareni: {recipe.cooking_time} min</span>' if recipe.cooking_time else ''}
{f'<span>{recipe.servings} porci</span>' if recipe.servings else ''}
</div>
<div style="display:grid;grid-template-columns:1fr 2fr;gap:2rem;margin-top:2rem;">
<section><h2 style="font-size:1.125rem;font-weight:900;border-bottom:1px solid #E4DAC8;padding-bottom:0.5rem;">Ingredience</h2><ul style="margin-top:1rem;padding-left:1.25rem;">{ingredients_html}</ul></section>
<section><h2 style="font-size:1.125rem;font-weight:900;">Postup</h2><ol style="margin-top:1rem;padding-left:1.25rem;">{instructions_html}</ol></section>
</div>
{f'<section style="margin-top:2rem;"><h3 style="font-size:0.875rem;font-weight:900;">Nutriční hodnoty</h3><dl style="display:grid;grid-template-columns:repeat(4,1fr);gap:0.5rem;margin-top:0.5rem;">{nutrition_html}</dl></section>' if nutrition_html else ''}
<div style="margin-top:3rem;padding:2rem;text-align:center;background:#FFFFFF;border:1px solid #E4DAC8;border-radius:1.5rem;">
<p style="font-size:1.25rem;font-weight:900;">Chcete víc takových receptů s nákupním seznamem?</p>
<p style="color:#5E564C;margin-top:0.5rem;">Řeknete, kolik obědů a večeří chcete, a Uvařto vybere recepty — u každého uvidíte, co je tento týden ve slevě.</p>
<a href="/login" style="display:inline-block;margin-top:1rem;padding:0.875rem 2rem;background:#2E6B43;color:white;border-radius:0.75rem;text-decoration:none;font-weight:900;">Vytvořte si jídelníček zdarma</a>
</div>
</div>
<script type="application/ld+json">{json.dumps(schema_ld, ensure_ascii=False)}</script>'''

    html = template.replace('<!--ssr-outlet-->', recipe_html)
    title = f'{recipe.name} — Recept | Uvařto'
    desc = (recipe.description or recipe.name)[:160]
    canonical = f'{_site_url()}/recepty/{recipe.pk}/{recipe.slug}/'
    html = _replace_meta(html, title, desc, canonical)

    return HttpResponse(html, content_type="text/html")


def public_recipe_index_view(request):
    from diet_planner.models import Recipe
    from django.core.paginator import Paginator

    from diet_planner.services.public_recipes import canonical_public_recipes

    page_num = request.GET.get('page', 1)
    recipes = canonical_public_recipes().order_by('-created_at')
    paginator = Paginator(recipes, 24)
    page = paginator.get_page(page_num)

    cards = ''
    for r in page:
        cards += f'''<a href="{r.get_absolute_url()}" style="display:block;padding:1.5rem;background:#FFFFFF;border:1px solid #E4DAC8;border-radius:1rem;text-decoration:none;color:inherit;">
<h2 style="font-size:1.125rem;font-weight:bold;color:#241E1A;">{escape(r.name)}</h2>
{f'<p style="color:#5E564C;font-size:0.875rem;margin-top:0.25rem;">{escape((r.description or "")[:120])}</p>' if r.description else ''}
<div style="margin-top:0.5rem;font-size:0.75rem;color:#5E564C;">{f"{r.preparation_time} min" if r.preparation_time else ""}{f" | {r.servings} porcí" if r.servings else ""}</div>
</a>'''

    pagination = ''
    if page.has_previous():
        pagination += f'<a href="?page={page.previous_page_number()}" style="color:#2E6B43;margin-right:1rem;">Předchozí</a>'
    pagination += f'<span style="color:#5E564C;">Strana {page.number} z {paginator.num_pages}</span>'
    if page.has_next():
        pagination += f'<a href="?page={page.next_page_number()}" style="color:#2E6B43;margin-left:1rem;">Další</a>'

    index_html = f'''<div style="max-width:72rem;margin:0 auto;padding:3rem 1.5rem;background:#F7F3EC;color:#241E1A;">
<h1 style="font-size:2.5rem;font-weight:900;">Recepty</h1>
<p style="color:#5E564C;margin-top:0.5rem;">Prozkoumejte naše recepty s nutričními hodnotami a podrobnými postupy.</p>
<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:1.5rem;margin-top:2rem;">{cards}</div>
<div style="text-align:center;margin-top:2rem;">{pagination}</div>
<div style="margin-top:3rem;padding:2rem;text-align:center;background:#FFFFFF;border:1px solid #E4DAC8;border-radius:1.5rem;">
<p style="font-size:1.25rem;font-weight:900;">Chcete vlastní jídelníček na míru?</p>
<a href="/login" style="display:inline-block;margin-top:1rem;padding:0.875rem 2rem;background:#2E6B43;color:white;border-radius:0.75rem;text-decoration:none;font-weight:900;">Vytvořte si jídelníček zdarma</a>
</div>
</div>'''

    template = _get_index_template()
    if not template:
        raise Http404
    html = template.replace('<!--ssr-outlet-->', index_html)
    title = 'Recepty — Uvařto'
    desc = 'Prozkoumejte naše recepty s nutričními hodnotami a podrobnými postupy. Každý recept obsahuje ingredience, postup a nutriční hodnoty.'
    canonical = f'{_site_url()}/recepty/'
    html = _replace_meta(html, title, desc, canonical)

    return HttpResponse(html, content_type="text/html")


def security_txt_view(request):
    expires = (datetime.now(timezone.utc) + timedelta(days=365)).strftime("%Y-%m-%dT00:00:00.000Z")
    body = (
        "Contact: mailto:admin@kentakin.eu\n"
        f"Expires: {expires}\n"
        "Preferred-Languages: cs, en\n"
        f"Canonical: {settings.PUBLIC_SITE_URL.rstrip('/')}/.well-known/security.txt\n"
    )
    return HttpResponse(body, content_type="text/plain")


def robots_txt_view(request):
    body = (
        "User-agent: *\n"
        "Allow: /\n"
        "\n"
        "User-agent: SeznamBot\n"
        "Allow: /\n"
        "\n"
        f"Sitemap: {settings.PUBLIC_SITE_URL.rstrip('/')}/sitemap.xml\n"
    )
    return HttpResponse(body, content_type="text/plain")


_NOINDEX_SPA_PATHS = ('/nakup', '/hledat')


def _slash_route(path: str):
    """The slash form of `path` when that is a real (non-SPA) route, else None.

    The catch-all matches every URL, so Django's APPEND_SLASH never fires and
    /recepty got the landing shell (canonical=/) instead of the SSR index."""
    if path.endswith('/'):
        return None
    try:
        match = resolve(path + '/')
    except Resolver404:
        return None
    return None if match.func is react_app_view else path + '/'


def react_app_view(request):
    target = _slash_route(request.path)
    if target:
        query = request.META.get('QUERY_STRING', '')
        response = HttpResponsePermanentRedirect(target + ('?' + query if query else ''))
        if request.method not in ('GET', 'HEAD'):
            response.status_code = 308  # keep the method and body
        return response
    response = _react_app_response(request)
    # /nakup is a personal shopping list and /hledat duplicates the landing
    # page (it exists so signed-in users can reach search): keep both out of
    # search indexes.
    if any(request.path == p or request.path.startswith(p + '/') for p in _NOINDEX_SPA_PATHS):
        response['X-Robots-Tag'] = 'noindex, nofollow'
    return response


def _react_app_response(request):
    path_str = request.path.lstrip('/')

    if path_str and '.' in path_str and not path_str.endswith('.html'):
        logger.warning(f"Static asset 404 intercepted by catch-all: {path_str}")
        raise Http404(f"Asset '{path_str}' not found in static storage.")

    normalized = '/' + path_str.rstrip('/')
    if normalized != '/':
        normalized = normalized.rstrip('/')

    prerendered_file = PRERENDERED_ROUTES.get(normalized)
    if prerendered_file:
        for base_dir in [settings.STATIC_ROOT, settings.REACT_BUILD_DIR]:
            candidate = base_dir / "prerendered" / prerendered_file
            if candidate.exists():
                try:
                    with open(candidate, 'r', encoding='utf-8') as f:
                        return HttpResponse(f.read(), content_type="text/html")
                except Exception as e:
                    logger.error(f"Error reading prerendered {candidate}: {e}")
                    break

    index_locations = [
        settings.STATIC_ROOT / "index.html",
        settings.REACT_BUILD_DIR / "index.html"
    ]

    for index_path in index_locations:
        if index_path.exists():
            try:
                with open(index_path, 'r', encoding='utf-8') as f:
                    return HttpResponse(f.read(), content_type="text/html")
            except Exception as e:
                logger.error(f"Error reading index.html at {index_path}: {e}")

    return HttpResponse(
        "<h1>Deployment Error</h1><p>index.html not found. Check build logs for npm run build errors.</p>",
        status=200
    )

