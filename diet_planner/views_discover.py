"""First-visit API (spec 2026-11-03): anonymous search, sheet, deals, list."""
from django.core.cache import cache
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from billing.entitlements import saved_list_allowance
from diet_planner.client_ip import client_ip
from diet_planner.models import CuratedRecipe, SavedShoppingList
from diet_planner.services.discover import discover
from diet_planner.services.discover_cards import image_url, recipe_card, recipe_sheet
from diet_planner.services.discover_guard import (
    challenge_needed, result_key, verify_challenge,
)
from diet_planner.services.recipe_deals import active_deal_index
from diet_planner.services.shopping_compose import (
    PEOPLE_MAX, PEOPLE_MIN, compose_shopping_list, people_note,
)
from diet_planner.throttles import (
    ComposeThrottle, DiscoverBurstThrottle, DiscoverDayThrottle, DiscoverSheetThrottle,
)

_RESULT_TTL = 60 * 60 * 24
# A fallback (LLM failed or budget spent) or a reading that matched nothing
# is a worse answer than the next request may get: keep it briefly.
_FALLBACK_TTL = 60 * 5
_PAGE_SIZE = 4
_MAX_PAGE = 14
_MAX_CACHED_IDS = (_MAX_PAGE + 1) * _PAGE_SIZE  # 60
_MAX_LIST_RECIPES = 12


def _ok(data, code=status.HTTP_200_OK):
    return Response({'status': 'success', 'data': data}, status=code)


def _err(code, message, http):
    return Response({'status': 'error', 'code': code, 'error': message}, status=http)


def _ident(request):
    return client_ip(request)


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _published(ids):
    if not isinstance(ids, list):
        return []
    ids = list(dict.fromkeys(int(i) for i in ids if str(i).isdigit()))[:_MAX_LIST_RECIPES]
    by_id = {r.id: r for r in CuratedRecipe.objects.filter(
        id__in=ids, status=CuratedRecipe.Status.PUBLISHED)}
    return [by_id[i] for i in ids if i in by_id]


def _published_in_order(ids):
    """PUBLISHED recipes for ids, in the given order (unpublished ones drop out)."""
    by_id = {r.id: r for r in CuratedRecipe.objects.filter(
        id__in=ids, status=CuratedRecipe.Status.PUBLISHED)}
    return [by_id[i] for i in ids if i in by_id]


def _ids_page(ids, page):
    start = page * _PAGE_SIZE
    return ids[start:start + _PAGE_SIZE]


# Public endpoints authenticate nothing: a stale JWT in the header must not
# 401 an anonymous call. Throttles then key by client IP for everyone.
class DiscoverView(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [DiscoverBurstThrottle, DiscoverDayThrottle]

    def post(self, request):
        q = str(request.data.get('q', '') or '')[:300]
        page = min(max(_int(request.data.get('page', 0) or 0, 0), 0), _MAX_PAGE)
        ident = _ident(request)
        token = request.data.get('turnstile_token', '')
        if token:
            verify_challenge(token, ident)
        if challenge_needed(ident):
            return _err('CHALLENGE_REQUIRED', 'Potvrď prosím, že nejsi robot.', status.HTTP_403_FORBIDDEN)

        # Only the search OUTPUT is cached (labels, flags, ranked ids); cards
        # are built per request so deals are always this week's and paging
        # costs no LLM call. The LLM budget is enforced inside discover().
        key = result_key(q)
        cached = cache.get(key)
        if cached is None:
            result = discover(q, 0, llm_allowed=bool(q), page_size=_PAGE_SIZE)
            cached = {'understood': result['understood'], 'exact': result['exact'],
                      'fallback': result['fallback'], 'medical_note': result['medical_note'],
                      'ids': list(result['ranked_ids'])[:_MAX_CACHED_IDS]}
            # A fallback or a no-match reading is a worse answer than the next
            # LLM read may give (readings vary run to run): keep it briefly.
            weak = q and (cached['fallback'] or not cached['exact'])
            cache.set(key, cached, _FALLBACK_TTL if weak else _RESULT_TTL)

        # An empty recipes list with exact=False (nothing meets the restrictions)
        # is a valid answer and passes through as is.
        ids = cached['ids']
        index, slugs = active_deal_index(), {}
        recipes = _published_in_order(_ids_page(ids, page))
        return _ok({
            'understood': cached['understood'], 'exact': cached['exact'],
            'fallback': cached['fallback'], 'medical_note': cached['medical_note'],
            'recipes': [recipe_card(r, deal_index=index, slug_cache=slugs) for r in recipes],
            'has_more': len(ids) > (page + 1) * _PAGE_SIZE,
        })


_POPULAR_COUNT = 6
_POPULAR_TTL = 60 * 60


class PopularRecipesView(APIView):
    """Popular mains for the signed-in home before the user has searched
    (owner choice 2026-11-30). The no-LLM popularity ranking: no AI cost, no
    robot challenge, not counted against the search quota. Ids cached an hour;
    cards (with this week's deals) built per request."""
    authentication_classes = []
    permission_classes = []
    throttle_classes = [DiscoverSheetThrottle]

    def get(self, request):
        ids = cache.get('discover:popular')
        if ids is None:
            ids = list(discover('', 0, llm_allowed=False, page_size=_POPULAR_COUNT)['ranked_ids'])[:_POPULAR_COUNT]
            cache.set('discover:popular', ids, _POPULAR_TTL)
        index, slugs = active_deal_index(), {}
        return _ok({'recipes': [recipe_card(r, deal_index=index, slug_cache=slugs)
                                for r in _published_in_order(ids)]})


class DiscoverRecipeView(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [DiscoverSheetThrottle]

    def get(self, request, pk: int):
        recipe = get_object_or_404(CuratedRecipe, pk=pk, status=CuratedRecipe.Status.PUBLISHED)
        return _ok(recipe_sheet(recipe, deal_index=active_deal_index(), slug_cache={}))


class DealsThisWeekView(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [DiscoverSheetThrottle]

    def get(self, request):
        deals = sorted(active_deal_index().values(), key=lambda d: d['valid_until'])
        return _ok({'deals': [{
            'canonical': d['canonical'], 'name': d['display_name'], 'shop': d['shop'],
            'valid_until': d['valid_until'],
        } for d in deals[:12]]})


class ShoppingListComposeView(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [ComposeThrottle]

    def post(self, request):
        recipes = _published(request.data.get('recipe_ids') or [])
        asked = _int(request.data.get('people', 2), 2)
        people = min(max(asked, PEOPLE_MIN), PEOPLE_MAX)
        lines = compose_shopping_list(recipes, people=people, deal_index=active_deal_index())
        return _ok({'recipes': [recipe_card(r, deal_index={}, slug_cache={}) for r in recipes],
                    'lines': lines, 'people': people, 'people_note': people_note(asked)})


def _saved_list_payload(saved, by_id):
    """A saved list as the pages read it: the recipes still published, in saved order."""
    recipes = [by_id[i] for i in (saved.recipe_ids or []) if i in by_id]
    return {'id': saved.id, 'recipe_ids': [r.id for r in recipes], 'people': saved.people,
            'at_home': saved.at_home, 'query': saved.query,
            'created_at': saved.created_at.isoformat(),
            'recipes': [{'id': r.id, 'name': r.name_cs, 'image_url': image_url(r)} for r in recipes]}


class SavedShoppingListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        lists = list(SavedShoppingList.objects.filter(user=request.user)[:20])
        # One query for every recipe on the page; unpublished ones drop out.
        all_ids = {i for l in lists for i in (l.recipe_ids or []) if isinstance(i, int)}
        by_id = {r.id: r for r in CuratedRecipe.objects.filter(
            id__in=all_ids, status=CuratedRecipe.Status.PUBLISHED)}
        return _ok({'lists': [_saved_list_payload(l, by_id) for l in lists],
                    'allowance': saved_list_allowance(request.user)})

    def post(self, request):
        allowance = saved_list_allowance(request.user)
        if not allowance['can_save']:
            return _err('LIST_LIMIT',
                        f"Tento měsíc už máš uložené {allowance['limit']} seznamy. S předplatným bez omezení.",
                        status.HTTP_402_PAYMENT_REQUIRED)
        recipes = _published(request.data.get('recipe_ids') or [])
        if not recipes:
            return _err('EMPTY_LIST', 'Seznam je prázdný.', status.HTTP_400_BAD_REQUEST)
        asked = _int(request.data.get('people', 2) or 2, 2)
        people = min(max(asked, PEOPLE_MIN), PEOPLE_MAX)
        at_home = request.data.get('at_home') or []
        saved = SavedShoppingList.objects.create(
            user=request.user, recipe_ids=[r.id for r in recipes], people=people,
            at_home=[str(k)[:120] for k in (at_home if isinstance(at_home, list) else [])][:200],
            query=str(request.data.get('query', '') or '')[:300])
        return _ok({'id': saved.id, 'people': people, 'people_note': people_note(asked)},
                   status.HTTP_201_CREATED)


class SavedShoppingListDetailView(APIView):
    """One saved list, so it has its own link (/nakup?seznam=<id>)."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        saved = SavedShoppingList.objects.filter(user=request.user, pk=pk).first()
        if saved is None:
            return _err('NOT_FOUND', 'Seznam nenalezen.', status.HTTP_404_NOT_FOUND)
        by_id = {r.id: r for r in CuratedRecipe.objects.filter(
            id__in=[i for i in (saved.recipe_ids or []) if isinstance(i, int)],
            status=CuratedRecipe.Status.PUBLISHED)}
        return _ok(_saved_list_payload(saved, by_id))
