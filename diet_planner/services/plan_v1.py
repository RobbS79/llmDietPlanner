"""One sentence -> a saved plan, with or without an account (KAN-2325 step 1).

Free and paid (owner, 2026-12-27): plan 1 is free with no account; plan 2 is
free once the visitor gives an email (step 2, so for now a device that already
has a guest plan gets EMAIL_REQUIRED); plan 3 onwards is the paid tiers.
Signed-in users go through the same allowance as the classic form.

A plan is built from our own recipes only (plan_builder): nothing here asks
Gemini to write a recipe, so a guest can never cost more than the one reading
call. Guest limits: 1 plan per device, 20 a day per IP (mobile users share
addresses) and a daily total cap. The cookie token and the IP are stored only
as HMACs. Guest plans are deleted after 30 days (purge_guest_plans).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from diet_planner.models import DietaryGoal, DietaryPlan
from diet_planner.services.allergens import allergens_for_goal
from diet_planner.services.meal_locator import POOL_SLOTS, meal_dishes
from diet_planner.services.plan_builder import PlanDraft, build_plan
from diet_planner.services.request_reader import RequestReading
from diet_planner.services.shopping_compose import shopping_amount

GUEST_COOKIE = 'uvarto_guest'
GUEST_DAYS = 30

# EN: We'll send your second free plan by email. Please enter it.
EMAIL_REQUIRED_CS = 'Druhý plán zdarma ti pošleme na e-mail. Zadej ho prosím.'
# EN: Too many plans from this connection today. Try again tomorrow.
IP_LIMIT_CS = 'Z tohoto připojení už je dnes plánů moc. Zkus to prosím zítra.'
# EN: We've made too many plans without an account today. Try again tomorrow or sign in.
DAILY_CAP_CS = 'Dnes už jsme bez účtu udělali plánů moc. Zkus to zítra, nebo se přihlas.'


class PlanRefused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


@dataclass
class Created:
    goal: Optional[DietaryGoal]
    draft: PlanDraft
    guest_token: Optional[str] = None
    reading: Dict[str, Any] = field(default_factory=dict)


def _hmac(value: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f'plan-v1:{value}'.encode(),
                    hashlib.sha256).hexdigest()


def guest_hash(token: Optional[str]) -> str:
    return _hmac(f'guest:{token}') if token else ''


def ip_hash(ip: Optional[str]) -> str:
    return _hmac(f'ip:{ip}') if ip else ''


def _today_start():
    return timezone.now() - timedelta(days=1)


def check_guest_limits(*, token: Optional[str], ip: Optional[str]) -> None:
    """Raise PlanRefused when this guest may not make another plan now."""
    guests = DietaryGoal.objects.filter(user__isnull=True).exclude(guest_token_hash='')
    if token and guests.filter(guest_token_hash=guest_hash(token)).exists():
        raise PlanRefused(403, 'EMAIL_REQUIRED', EMAIL_REQUIRED_CS)
    recent = guests.filter(created_at__gte=_today_start())
    if ip and recent.filter(guest_ip_hash=ip_hash(ip)).count() >= settings.PLAN_V1_GUEST_PER_IP_DAY:
        raise PlanRefused(429, 'IP_LIMIT', IP_LIMIT_CS)
    if recent.count() >= settings.PLAN_V1_GUEST_DAILY_CAP:
        raise PlanRefused(429, 'DAILY_CAP', DAILY_CAP_CS)


def _goal_fields(text: str, reading: RequestReading) -> Dict[str, Any]:
    counts = {DietaryGoal.POOL_COUNT_FIELDS[s]: reading.meals.get(s, 0) for s in POOL_SLOTS}
    return dict(prompt=text, country='CZ', city='', currency='CZK', language_code='cs',
                status=DietaryGoal.StatusChoices.COMPLETED, completed_at=timezone.now(),
                **counts)


def create_plan(*, text: str, reading: RequestReading, user=None, guest_token: Optional[str] = None,
                ip: Optional[str] = None, allowance=None, seed: Any = None) -> Created:
    """Build and save one plan. A kind we cannot do yet saves nothing and uses
    no allowance. Guests: call check_guest_limits first (the view does)."""
    draft = build_plan(reading, allergens=_profile_allergens(user, text),
                       seed=seed if seed is not None else secrets.randbits(32))
    reading_dict = reading.to_dict()
    if draft.not_yet:
        return Created(goal=None, draft=draft, reading=reading_dict)

    token = None
    with transaction.atomic():
        fields = _goal_fields(text, reading)
        fields['reading'] = json.dumps({'reading': reading_dict, 'notes': draft.notes},
                                       ensure_ascii=False)
        if user is None:
            token = guest_token or secrets.token_urlsafe(32)
            fields.update(guest_token_hash=guest_hash(token), guest_ip_hash=ip_hash(ip),
                          is_free_generation=True)
        else:
            fields['is_free_generation'] = bool(allowance and allowance.free)
        goal = DietaryGoal.objects.create(user=user, **fields)
        meals = []
        for meal in draft.meals:
            meal = dict(meal)
            meal['meal_identifier'] = f"{goal.id}:{meal['slot']}:{meal['index']}"
            meals.append(meal)
        DietaryPlan.objects.create(dietary_goal=goal, meals=meals, days=[], currency='CZK',
                                   grounding_debug={'plan_v1': True})
        if allowance is not None:
            allowance.use()
    return Created(goal=goal, draft=draft, guest_token=token, reading=reading_dict)


def can_open(goal: DietaryGoal, *, user=None, guest_token: Optional[str] = None) -> bool:
    if goal.user_id is not None:
        return bool(user is not None and getattr(user, 'is_authenticated', False)
                    and user.id == goal.user_id)
    return bool(guest_token and goal.guest_token_hash
                and hmac.compare_digest(goal.guest_token_hash, guest_hash(guest_token)))


def plan_shopping_list(meals: List[dict], *, deal_index: Dict[str, dict]) -> List[Dict[str, Any]]:
    """One list for the whole plan. Every dish counts its OWN people: the
    vegetarian main is bought for 1, the meat for 5, the shared rice for 6.
    A dish's `meal` is one person's portion (a meal dict with ingredients, or
    a single ingredient row for a plain příloha)."""
    merged: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for meal in meals or []:
        for dish in meal_dishes(meal):
            portion = dish.get('meal') or {}
            rows = portion.get('ingredients') if 'ingredients' in portion else [portion]
            people = dish.get('people') or 1
            for ing in rows or []:
                if not isinstance(ing, dict) or ing.get('optional'):
                    continue
                canonical = (ing.get('canonical') or ing.get('name') or '').strip().lower()
                if not canonical:
                    continue
                unit = (ing.get('unit') or '').strip()
                line = merged.setdefault((canonical, unit.lower()), {
                    'name': ing.get('name') or canonical, 'canonical': canonical, 'unit': unit,
                    'raw': 0.0, 'has_qty': False, 'dishes': [], 'uses': 0,
                    'deal': deal_index.get(canonical),
                })
                line['uses'] += 1
                qty = ing.get('quantity')
                if isinstance(qty, (int, float)) and not isinstance(qty, bool) and qty > 0:
                    line['raw'] += qty * people
                    line['has_qty'] = True
                name = dish.get('name') or ''
                if name not in line['dishes']:
                    line['dishes'].append(name)
    out = []
    for line in merged.values():
        amount, unit = shopping_amount(line['raw'] if line['has_qty'] else None, line['unit'])
        out.append({'name': line['name'], 'canonical': line['canonical'], 'amount': amount,
                    'unit': unit, 'needed_by': line['uses'], 'dishes': line['dishes'],
                    'deal': line['deal']})
    out.sort(key=lambda l: (l['deal'] is None, l['name'].lower()))
    return out


def stored_reading(goal: DietaryGoal) -> Dict[str, Any]:
    try:
        data = json.loads(goal.reading or '{}')
    except (TypeError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def _public_dish(dish: dict, cards: Dict[int, dict]) -> Dict[str, Any]:
    keep = ('role', 'recipe_id', 'side_key', 'name', 'people', 'dietary_tags', 'diet', 'nearest')
    out = {k: dish.get(k) for k in keep}
    out['card'] = cards.get(dish.get('recipe_id'))
    return out


def _cards(meals: List[dict], deal_index: Dict[str, dict]) -> Dict[int, dict]:
    """Photo, time and deals for every recipe dish, in one query."""
    from diet_planner.models import CuratedRecipe
    from diet_planner.services.discover_cards import recipe_card
    ids = {d.get('recipe_id') for m in meals for d in meal_dishes(m) if d.get('recipe_id')}
    slugs: Dict[str, Any] = {}
    return {r.id: recipe_card(r, deal_index=deal_index, slug_cache=slugs)
            for r in CuratedRecipe.objects.filter(id__in=ids)}


def payload(*, meals: List[dict], notes: List[str], reading: Dict[str, Any],
            deal_index: Dict[str, dict], goal: Optional[DietaryGoal] = None) -> Dict[str, Any]:
    """What the plan screen reads, for a preview (goal None) or a saved plan."""
    cards = _cards(meals, deal_index)
    guest = goal is not None and goal.user_id is None
    return {
        'id': goal.id if goal is not None else None,
        'guest': guest,
        'reading': reading or {},
        'notes': notes or [],
        'not_yet': False,
        'meals': [{'meal_identifier': m.get('meal_identifier'), 'slot': m.get('slot'),
                   'index': m.get('index'), 'kind': m.get('kind'), 'label': m.get('label'),
                   'dishes': [_public_dish(d, cards) for d in meal_dishes(m)]} for m in meals],
        'shopping_list': plan_shopping_list(meals, deal_index=deal_index),
        'expires_at': (goal.created_at + timedelta(days=GUEST_DAYS)).isoformat() if guest else None,
    }


def plan_payload(goal: DietaryGoal, *, deal_index: Dict[str, dict]) -> Dict[str, Any]:
    plan = DietaryPlan.objects.filter(dietary_goal=goal).first()
    saved = stored_reading(goal)
    return payload(meals=(plan.meals or []) if plan else [], notes=saved.get('notes') or [],
                   reading=saved.get('reading') or {}, deal_index=deal_index, goal=goal)


def preview_plan(*, text: str, reading: RequestReading, user=None, seed: Any = 0) -> PlanDraft:
    """The plan as it would be saved, saving nothing (chip edits)."""
    return build_plan(reading, allergens=_profile_allergens(user, text), seed=seed)


def _profile_allergens(user, text: str) -> Iterable[str]:
    if user is None:
        return ()
    # A fresh user row: the request's may carry a stale cached profile.
    return allergens_for_goal(DietaryGoal(user=type(user).objects.get(pk=user.pk), prompt=text))


def purge_guest_plans(*, now=None) -> int:
    """Delete guest plans older than GUEST_DAYS (allergies are health data).
    Plans linked to an account are never touched."""
    cutoff = (now or timezone.now()) - timedelta(days=GUEST_DAYS)
    stale = DietaryGoal.objects.filter(user__isnull=True, created_at__lt=cutoff)
    count = stale.count()
    stale.delete()
    return count
