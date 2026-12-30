"""One sentence -> plan, with or without an account (KAN-2325 step 1).

Owner decisions 2026-12-27/30:
  - plan 1 is free with no account; plan 2 needs an email (step 2), so a
    device that already has a guest plan is refused with EMAIL_REQUIRED;
  - guest limits: 20 a day per IP, 1 per device, and a daily total cap;
  - a guest plan uses only our own recipes (no Gemini-written ones);
  - allergies are health data: the reading is stored encrypted and guest
    plans are deleted after 30 days;
  - PLAN_V1_ENABLED stays off until step 2 is done; staff can preview.
  - an allergy can never be relaxed: chips edited in the browser cannot drop
    one the sentence names.
"""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from diet_planner.models import DietaryGoal, DietaryPlan
from login_app.models import UserProfile
from diet_planner.services import plan_v1
from diet_planner.services.request_reader import DietNeed, RequestReading, reading_from_client
from diet_planner.tests.test_recipe_replace import make_recipe

CHICKEN = {'name': 'kuřecí prsa', 'quantity': 150, 'unit': 'g', 'canonical': 'chicken-breast'}
CAULI = {'name': 'květák', 'quantity': 250, 'unit': 'g', 'canonical': 'cauliflower'}
WALNUTS = {'name': 'vlašské ořechy', 'quantity': 30, 'unit': 'g', 'canonical': 'walnuts'}
NUT_TEXT = 'Večeře pro 4, syn má alergii na ořechy'


def corpus():
    for i in range(3):
        make_recipe(name_cs=f'Kuře po domácku {i}', meal_types=['dinner'], dish_role='main',
                    dish_family=f'kure{i}', ingredients=[CHICKEN], side_options=['ryze'])
        make_recipe(name_cs=f'Zeleninové kari {i}', meal_types=['dinner'], dish_role='main',
                    dish_family=f'kari{i}', ingredients=[CAULI], dietary_tags=['vegetarian'],
                    side_options=['ryze'])
    make_recipe(name_cs='Kuře s ořechy', meal_types=['dinner'], dish_role='main',
                dish_family='orech', ingredients=[CHICKEN, WALNUTS], side_options=['ryze'])


def client_reading(**kw):
    base = {'kind': 'normal', 'meals': {'dinner': 1}, 'people': 4, 'max_time_minutes': None,
            'diets': [], 'allergies': [], 'unhandled_allergies': [], 'guessed': []}
    base.update(kw)
    return base


class ReadingFromClientTest(SimpleTestCase):
    """The chips the browser sends back are untrusted input."""

    def test_round_trip(self):
        reading = reading_from_client('3 večeře pro 6, jeden vegetarián', client_reading(
            meals={'dinner': 3}, people=6, diets=[{'tag': 'vegetarian', 'people': 1}],
            guessed=['max_time_minutes'], max_time_minutes=30))
        self.assertEqual(reading.meals, {'dinner': 3})
        self.assertEqual(reading.people, 6)
        self.assertEqual([(d.tag, d.people) for d in reading.diets], [('vegetarian', 1)])
        self.assertEqual(reading.max_time_minutes, 30)
        self.assertEqual(reading.guessed, {'max_time_minutes'})

    def test_an_allergy_in_the_sentence_cannot_be_removed(self):
        reading = reading_from_client(NUT_TEXT, client_reading(allergies=[]))
        self.assertIn('nuts', reading.allergies)

    def test_the_visitor_can_add_an_allergy(self):
        reading = reading_from_client('Večeře pro 2', client_reading(allergies=['fish', 'bogus']))
        self.assertEqual(reading.allergies, {'fish'})

    def test_values_are_clamped(self):
        reading = reading_from_client('x', client_reading(
            meals={'dinner': 99, 'hacks': 3}, people=500, max_time_minutes=-4,
            diets=[{'tag': 'carnivore'}, {'tag': 'vegan', 'people': 900}]))
        self.assertEqual(reading.meals, {'dinner': 14})
        self.assertEqual((reading.people, reading.people_asked), (20, 500))
        self.assertIsNone(reading.max_time_minutes)
        self.assertEqual([(d.tag, d.people) for d in reading.diets], [('vegan', None)])

    def test_garbage_falls_back_to_one_dinner(self):
        reading = reading_from_client('x', {'meals': 'lots', 'people': 'many', 'kind': 'rave'})
        self.assertEqual((reading.kind, reading.meals, reading.people), ('normal', {'dinner': 1}, 2))

    def test_unhandled_allergies_are_short_strings(self):
        reading = reading_from_client('x', client_reading(unhandled_allergies=['kiwi', 'a' * 500, 7]))
        self.assertEqual(reading.unhandled_allergies, {'kiwi'})


class PlanShoppingListTest(SimpleTestCase):
    def test_each_dish_counts_its_own_people(self):
        meals = [{'dishes': [
            {'role': 'main', 'name': 'Kuře', 'people': 5,
             'meal': {'ingredients': [{'name': 'kuřecí prsa', 'quantity': 150, 'unit': 'g',
                                       'canonical': 'chicken-breast'}]}},
            {'role': 'diet_main', 'name': 'Kari', 'people': 1,
             'meal': {'ingredients': [{'name': 'květák', 'quantity': 250, 'unit': 'g',
                                       'canonical': 'cauliflower'}]}},
            {'role': 'side', 'name': 'rýže', 'people': 6,
             'meal': {'name': 'rýže', 'quantity': 80, 'unit': 'g', 'canonical': 'rice'}},
        ]}, {'dishes': [
            {'role': 'side', 'name': 'rýže', 'people': 2,
             'meal': {'name': 'rýže', 'quantity': 80, 'unit': 'g', 'canonical': 'rice'}},
        ]}]
        lines = {l['canonical']: l for l in plan_v1.plan_shopping_list(meals, deal_index={})}
        self.assertEqual(lines['chicken-breast']['amount'], 750)
        self.assertEqual(lines['cauliflower']['amount'], 250)
        self.assertEqual(lines['rice']['amount'], 640)  # 80 g x (6 + 2), one line
        self.assertEqual(lines['rice']['needed_by'], 2)

    def test_old_meal_without_dishes_is_one_dish(self):
        meal = {'name': 'Guláš', 'curated_recipe_id': 1, 'servings': 2,
                'ingredients': [{'name': 'hovězí', 'quantity': 200, 'unit': 'g', 'canonical': 'beef'}]}
        lines = plan_v1.plan_shopping_list([meal], deal_index={})
        self.assertEqual(lines[0]['amount'], 200)


@override_settings(PLAN_V1_ENABLED=True)
class GuestPlanTest(TestCase):
    def setUp(self):
        corpus()
        self.client = APIClient(REMOTE_ADDR='203.0.113.7')

    def create(self, text=NUT_TEXT, client=None, **reading):
        return (client or self.client).post('/api/plan/', {
            'text': text, 'reading': client_reading(**reading)}, format='json')

    def test_a_guest_gets_plan_one_without_an_account(self):
        resp = self.create()
        self.assertEqual(resp.status_code, 201, resp.content)
        data = resp.json()['data']
        self.assertIn('Hlídáme: ořechy. Přesto zkontroluj složení.', data['notes'])
        goal = DietaryGoal.objects.get(id=data['id'])
        self.assertIsNone(goal.user)
        self.assertTrue(goal.guest_token_hash)
        self.assertIn('uvarto_guest', resp.cookies)
        self.assertTrue(resp.cookies['uvarto_guest']['httponly'])
        self.assertNotEqual(resp.cookies['uvarto_guest'].value, goal.guest_token_hash)

    def test_the_plan_never_serves_the_nut_recipe(self):
        data = self.create().json()['data']
        names = [d['name'] for m in data['meals'] for d in m['dishes']]
        self.assertTrue(names)
        self.assertNotIn('Kuře s ořechy', names)

    def test_the_reading_is_stored_encrypted(self):
        data = self.create().json()['data']
        from django.db import connection
        with connection.cursor() as cur:
            cur.execute('SELECT reading FROM diet_planner_dietarygoal WHERE id = %s', [data['id']])
            raw = cur.fetchone()[0]
        self.assertNotIn('nuts', raw)
        self.assertIn('nuts', DietaryGoal.objects.get(id=data['id']).reading)

    def test_the_guest_opens_the_plan_and_list_with_the_cookie(self):
        data = self.create().json()['data']
        resp = self.client.get(f"/api/plan/{data['id']}/")
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertTrue(resp.json()['data']['shopping_list'])

    def test_another_browser_cannot_open_it(self):
        data = self.create().json()['data']
        self.assertEqual(APIClient().get(f"/api/plan/{data['id']}/").status_code, 404)

    def test_a_signed_in_stranger_cannot_open_it(self):
        data = self.create().json()['data']
        other = APIClient()
        other.force_authenticate(User.objects.create(username='someone'))
        self.assertEqual(other.get(f"/api/plan/{data['id']}/").status_code, 404)

    def test_the_second_guest_plan_on_a_device_needs_an_email(self):
        self.assertEqual(self.create().status_code, 201)
        resp = self.create()
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()['code'], 'EMAIL_REQUIRED')

    def test_twenty_a_day_per_ip(self):
        for _ in range(20):
            self.assertEqual(self.create(client=APIClient(REMOTE_ADDR='198.51.100.1')).status_code, 201)
        resp = self.create(client=APIClient(REMOTE_ADDR='198.51.100.1'))
        self.assertEqual((resp.status_code, resp.json()['code']), (429, 'IP_LIMIT'))
        self.assertEqual(self.create(client=APIClient(REMOTE_ADDR='198.51.100.2')).status_code, 201)

    @override_settings(PLAN_V1_GUEST_DAILY_CAP=2)
    def test_the_daily_total_cap(self):
        for ip in ('192.0.2.1', '192.0.2.2'):
            self.assertEqual(self.create(client=APIClient(REMOTE_ADDR=ip)).status_code, 201)
        resp = self.create(client=APIClient(REMOTE_ADDR='192.0.2.3'))
        self.assertEqual((resp.status_code, resp.json()['code']), (429, 'DAILY_CAP'))

    def test_yesterdays_plans_do_not_count(self):
        for _ in range(20):
            self.create(client=APIClient(REMOTE_ADDR='198.51.100.9'))
        DietaryGoal.objects.update(created_at=timezone.now() - timedelta(days=1, minutes=1))
        self.assertEqual(self.create(client=APIClient(REMOTE_ADDR='198.51.100.9')).status_code, 201)

    def test_a_guest_plan_never_asks_gemini(self):
        with patch('diet_planner.llm_service.GeminiService') as gemini:
            self.assertEqual(self.create(people=2, meals={'dinner': 3}).status_code, 201)
        gemini.assert_not_called()

    def test_a_kind_we_cannot_do_yet_makes_no_plan(self):
        resp = self.create(text='Tapas pro 6', kind='table', table_style='small_plates',
                           meals={'dinner': 1})
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertTrue(resp.json()['data']['not_yet'])
        self.assertFalse(DietaryGoal.objects.exists())

    def test_a_meal_count_is_required(self):
        resp = self.create(meals={})
        self.assertEqual(resp.status_code, 201)  # falls back to one dinner
        self.assertEqual(len(resp.json()['data']['meals']), 1)

    def test_one_vegetarian_gets_their_own_dish(self):
        data = self.create(text='Večeře pro 6, jeden vegetarián', people=6,
                           diets=[{'tag': 'vegetarian', 'people': 1}]).json()['data']
        dishes = data['meals'][0]['dishes']
        veg = [d for d in dishes if d['role'] == 'diet_main']
        self.assertEqual([(d['people'], 'vegetarian' in d['dietary_tags']) for d in veg], [(1, True)])


@override_settings(PLAN_V1_ENABLED=True)
class SignedInPlanTest(TestCase):
    def setUp(self):
        corpus()
        self.user = User.objects.create(username='cook')
        self.profile, _ = UserProfile.objects.get_or_create(user=self.user)
        self.profile.email_verified = True
        self.profile.save()
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def create(self):
        return self.client.post('/api/plan/', {'text': 'Večeře pro 2',
                                               'reading': client_reading(people=2)}, format='json')

    def test_a_user_plan_uses_a_free_generation(self):
        before = self.profile.free_generations_remaining
        resp = self.create()
        self.assertEqual(resp.status_code, 201, resp.content)
        goal = DietaryGoal.objects.get(id=resp.json()['data']['id'])
        self.assertEqual(goal.user, self.user)
        self.assertEqual(goal.status, DietaryGoal.StatusChoices.COMPLETED)
        self.assertTrue(DietaryPlan.objects.filter(dietary_goal=goal).exists())
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.free_generations_remaining, before - 1)
        self.assertEqual(self.client.get(f"/api/plan/{goal.id}/").status_code, 200)

    def test_no_plans_left_is_payment_required(self):
        self.profile.free_generations_remaining = 0
        self.profile.save()
        resp = self.create()
        self.assertEqual((resp.status_code, resp.json()['code']), (402, 'PAYMENT_REQUIRED'))

    def test_the_profile_allergy_is_blocked_too(self):
        self.profile.dietary_preferences = {'allergies': ['nuts']}
        self.profile.save()
        for _ in range(3):
            data = self.create().json()['data']
            self.profile.free_generations_remaining = 2
            self.profile.save()
            names = [d['name'] for m in data['meals'] for d in m['dishes']]
            self.assertNotIn('Kuře s ořechy', names)


class SwitchTest(TestCase):
    def test_off_by_default_is_not_found(self):
        resp = APIClient().post('/api/plan/', {'text': 'x', 'reading': client_reading()},
                                format='json')
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(APIClient().post('/api/plan/read/', {'text': 'x'}, format='json').status_code, 404)

    def test_staff_can_preview_while_off(self):
        corpus()
        staff = User.objects.create(username='robert', is_staff=True)
        UserProfile.objects.update_or_create(user=staff, defaults={'email_verified': True})
        client = APIClient()
        client.force_authenticate(staff)
        resp = client.post('/api/plan/', {'text': 'Večeře pro 2', 'reading': client_reading()},
                           format='json')
        self.assertEqual(resp.status_code, 201, resp.content)


@override_settings(PLAN_V1_ENABLED=True)
class ReadViewTest(TestCase):
    def test_reads_a_sentence_for_a_guest(self):
        fake = RequestReading(meals={'dinner': 1}, people=4, allergies={'nuts'})
        with patch('diet_planner.views_plan_v1.read_request', return_value=fake) as read:
            resp = APIClient().post('/api/plan/read/', {'text': NUT_TEXT}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()['data']['people'], 4)
        self.assertEqual(resp.json()['data']['allergies'], ['nuts'])
        read.assert_called_once()

    def test_empty_or_huge_text_is_refused(self):
        self.assertEqual(APIClient().post('/api/plan/read/', {'text': ' '}, format='json').status_code, 400)
        self.assertEqual(APIClient().post('/api/plan/read/', {'text': 'a' * 501},
                                          format='json').status_code, 400)


class GuestPurgeTest(TestCase):
    def test_guest_plans_older_than_30_days_are_deleted(self):
        old = DietaryGoal.objects.create(user=None, prompt='p', country='CZ', currency='CZK',
                                         guest_token_hash='a' * 64)
        new = DietaryGoal.objects.create(user=None, prompt='p', country='CZ', currency='CZK',
                                         guest_token_hash='b' * 64)
        user = User.objects.create(username='kept')
        mine = DietaryGoal.objects.create(user=user, prompt='p', country='CZ', currency='CZK')
        DietaryGoal.objects.filter(id__in=[old.id, mine.id]).update(
            created_at=timezone.now() - timedelta(days=31))
        call_command('purge_guest_plans', verbosity=0)
        self.assertEqual(set(DietaryGoal.objects.values_list('id', flat=True)), {new.id, mine.id})


@override_settings(PLAN_V1_ENABLED=True, TURNSTILE_SECRET_KEY='s', TURNSTILE_SITE_KEY='k')
class GuestTurnstileTest(TestCase):
    """Owner: turn on the bot check before launch (KAN-2265). With both keys
    set, a guest plan needs a solved challenge."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        corpus()

    def post(self, **extra):
        return APIClient(REMOTE_ADDR='203.0.113.50').post('/api/plan/', {
            'text': 'Večeře pro 2', 'reading': client_reading(), **extra}, format='json')

    def test_without_a_token_it_asks_for_the_challenge(self):
        resp = self.post()
        self.assertEqual((resp.status_code, resp.json()['code']), (403, 'CHALLENGE'))
        self.assertEqual(resp.json()['site_key'], 'k')
        self.assertFalse(DietaryGoal.objects.exists())

    def test_a_solved_challenge_makes_the_plan(self):
        with patch('diet_planner.services.discover_guard._siteverify', return_value=True):
            self.assertEqual(self.post(turnstile='tok').status_code, 201)

    def test_a_failed_challenge_is_refused(self):
        with patch('diet_planner.services.discover_guard._siteverify', return_value=False):
            self.assertEqual(self.post(turnstile='tok').status_code, 403)


@override_settings(PLAN_V1_ENABLED=True)
class UnverifiedUserTest(TestCase):
    def test_an_unverified_email_is_refused_like_the_classic_form(self):
        user = User.objects.create(username='new')
        client = APIClient()
        client.force_authenticate(user)
        resp = client.post('/api/plan/', {'text': 'Večeře pro 2', 'reading': client_reading()},
                           format='json')
        self.assertEqual((resp.status_code, resp.json()['code']), (403, 'EMAIL_NOT_VERIFIED'))
        self.assertFalse(DietaryGoal.objects.exists())


@override_settings(PLAN_V1_ENABLED=True)
class PreviewTest(TestCase):
    """Editing a chip rebuilds the plan straight away (the demo). Previews save
    nothing and use no allowance; the plan is saved when the list is opened,
    and the same seed gives the same plan the visitor saw."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        corpus()
        self.client = APIClient(REMOTE_ADDR='203.0.113.80')

    def preview(self, seed=7, **reading):
        return self.client.post('/api/plan/preview/', {
            'text': NUT_TEXT, 'reading': client_reading(**reading), 'seed': seed}, format='json')

    def test_a_preview_saves_nothing(self):
        for people in (2, 3, 4):
            resp = self.preview(people=people)
            self.assertEqual(resp.status_code, 200, resp.content)
        self.assertFalse(DietaryGoal.objects.exists())
        data = resp.json()['data']
        self.assertIsNone(data['id'])
        self.assertTrue(data['meals'] and data['shopping_list'])
        self.assertIn('Hlídáme: ořechy. Přesto zkontroluj složení.', data['notes'])

    def test_previews_do_not_use_the_one_free_plan(self):
        for _ in range(5):
            self.preview()
        resp = self.client.post('/api/plan/', {'text': NUT_TEXT, 'reading': client_reading(),
                                               'seed': 7}, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)

    def test_saving_with_the_same_seed_gives_the_previewed_plan(self):
        for i in range(6):  # a bigger pool, so the seed matters
            make_recipe(name_cs=f'Kuře na víně {i}', meal_types=['dinner'], dish_role='main',
                        dish_family=f'vino{i}', ingredients=[CHICKEN], side_options=['ryze'])
        seen = [d['recipe_id'] for m in self.preview(meals={'dinner': 3}).json()['data']['meals']
                for d in m['dishes']]
        saved = self.client.post('/api/plan/', {'text': NUT_TEXT, 'seed': 7,
                                                'reading': client_reading(meals={'dinner': 3})},
                                 format='json').json()['data']
        self.assertEqual([d['recipe_id'] for m in saved['meals'] for d in m['dishes']], seen)

    def test_dish_cards_carry_photo_time_and_deals(self):
        dish = self.preview().json()['data']['meals'][0]['dishes'][0]
        self.assertTrue(dish['card']['image_url'])
        self.assertIn('matched', dish['card']['deals'])

    def test_off_switch_hides_the_preview(self):
        with override_settings(PLAN_V1_ENABLED=False):
            self.assertEqual(self.preview().status_code, 404)
