"""One sentence in, plan out (KAN-2325 step 1). Behind PLAN_V1_ENABLED.

POST /api/plan/read/   {text}            -> the reading (chips); no plan saved
POST /api/plan/preview/ {text, reading, seed} -> the plan, saved nowhere (chip edits)
POST /api/plan/        {text, reading, seed}  -> builds and saves the plan
GET  /api/plan/<id>/                     -> the plan and its shopping list

All three work without an account. A guest plan is opened with the httpOnly
cookie set when it was made; a signed-in user opens their own plans. While
the switch is off everything answers 404, except for staff (preview).
"""
import logging

from django.conf import settings
from django.http import Http404
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from diet_planner.client_ip import client_ip
from diet_planner.models import DietaryGoal
from diet_planner.services import plan_v1
from diet_planner.services.discover_guard import verify_challenge
from diet_planner.services.entitlement import entitlement
from diet_planner.services.recipe_deals import active_deal_index
from diet_planner.services.request_reader import read_request, reading_from_client
from diet_planner.throttles import PlanCreateThrottle, PlanPreviewThrottle, PlanReadThrottle

logger = logging.getLogger(__name__)

MAX_TEXT = 500
# EN: Write what you want to cook, in one sentence.
EMPTY_TEXT_CS = 'Napiš jednou větou, co chceš vařit.'
# EN: That's too long. One sentence is enough.
LONG_TEXT_CS = 'To je moc dlouhé. Stačí jedna věta.'
# EN: Please confirm you're not a robot.
CHALLENGE_CS = 'Potvrď prosím, že nejsi robot.'


def _signed_in(request):
    user = getattr(request, 'user', None)
    return user if user is not None and user.is_authenticated else None


def _require_switch(request):
    user = _signed_in(request)
    if not (settings.PLAN_V1_ENABLED or (user is not None and user.is_staff)):
        raise Http404


def _text(request):
    text = request.data.get('text') if isinstance(request.data, dict) else None
    text = ' '.join(str(text or '').split())
    if not text:
        return None, Response({'status': 'error', 'code': 'EMPTY', 'error': EMPTY_TEXT_CS}, status=400)
    if len(text) > MAX_TEXT:
        return None, Response({'status': 'error', 'code': 'TOO_LONG', 'error': LONG_TEXT_CS}, status=400)
    return text, None


def _refuse(status, code, message, **extra):
    return Response({'status': 'error', 'code': code, 'error': message, **extra}, status=status)


def _turnstile_on():
    return bool(getattr(settings, 'TURNSTILE_SECRET_KEY', '') and getattr(settings, 'TURNSTILE_SITE_KEY', ''))


class PlanReadView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PlanReadThrottle]

    def post(self, request):
        _require_switch(request)
        text, error = _text(request)
        if error:
            return error
        return Response({'status': 'success', 'data': read_request(text).to_dict()})


def _seed(request):
    seed = request.data.get('seed') if isinstance(request.data, dict) else None
    if isinstance(seed, int) and not isinstance(seed, bool) and 0 <= seed < 2 ** 32:
        return seed
    return None


class PlanPreviewView(APIView):
    """The plan for the current chips, saved nowhere and counted nowhere.
    Our own recipes only (no LLM), so it is cheap; throttled anyway."""
    permission_classes = [AllowAny]
    throttle_classes = [PlanPreviewThrottle]

    def post(self, request):
        _require_switch(request)
        text, error = _text(request)
        if error:
            return error
        reading = reading_from_client(text, request.data.get('reading'))
        draft = plan_v1.preview_plan(text=text, reading=reading, user=_signed_in(request),
                                     seed=_seed(request) or 0)
        if draft.not_yet:
            return Response({'status': 'success', 'data': {
                'id': None, 'not_yet': True, 'notes': draft.notes, 'reading': reading.to_dict(),
                'meals': [], 'shopping_list': []}})
        return Response({'status': 'success', 'data': plan_v1.payload(
            meals=draft.meals, notes=draft.notes, reading=reading.to_dict(),
            deal_index=active_deal_index())})


class PlanCreateView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PlanCreateThrottle]

    def post(self, request):
        _require_switch(request)
        text, error = _text(request)
        if error:
            return error
        reading = reading_from_client(text, request.data.get('reading'))
        user = _signed_in(request)
        ip = client_ip(request)
        token = request.COOKIES.get(plan_v1.GUEST_COOKIE)
        allowance = None
        try:
            if user is None:
                if _turnstile_on() and not verify_challenge(request.data.get('turnstile'), ip):
                    return _refuse(403, 'CHALLENGE', CHALLENGE_CS,
                                   site_key=settings.TURNSTILE_SITE_KEY)
                plan_v1.check_guest_limits(token=token, ip=ip)
            else:
                allowance = entitlement(user)
                if allowance.refusal:
                    return _refuse(*allowance.refusal)
            created = plan_v1.create_plan(text=text, reading=reading, user=user,
                                          guest_token=token, ip=ip, allowance=allowance,
                                          seed=_seed(request))
        except plan_v1.PlanRefused as refused:
            return _refuse(refused.status, refused.code, refused.message)

        if created.goal is None:
            return Response({'status': 'success', 'data': {
                'id': None, 'not_yet': True, 'notes': created.draft.notes,
                'reading': created.reading, 'meals': [], 'shopping_list': []}})
        payload = plan_v1.plan_payload(created.goal, deal_index=active_deal_index())
        response = Response({'status': 'success', 'data': payload}, status=201)
        if created.guest_token:
            response.set_cookie(
                plan_v1.GUEST_COOKIE, created.guest_token, max_age=plan_v1.GUEST_DAYS * 86400,
                httponly=True, secure=not settings.DEBUG, samesite='Lax', path='/api/plan/')
        return response


class PlanDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, goal_id: int):
        _require_switch(request)
        goal = DietaryGoal.objects.filter(id=goal_id).first()
        if goal is None or not plan_v1.can_open(goal, user=_signed_in(request),
                                                guest_token=request.COOKIES.get(plan_v1.GUEST_COOKIE)):
            raise Http404
        return Response({'status': 'success',
                         'data': plan_v1.plan_payload(goal, deal_index=active_deal_index())})
