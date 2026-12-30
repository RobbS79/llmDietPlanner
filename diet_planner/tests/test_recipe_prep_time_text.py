"""QA 2026-12-30 on prod: 5 of 7 recipes in a Gemini-written plan returned 500
("Recept nenalezen") because Gemini wrote preparation_time as "30 minut" and
Recipe.preparation_time is an integer field."""
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from diet_planner.models import DietaryGoal, DietaryPlan, Recipe

STEPS = ['Kuře nakrájej na kostky a osol. ' * 8, 'Opeč na pánvi dozlatova a podávej s rýží. ' * 8]


class MinutesTest(SimpleTestCase):
    def test_text_and_numbers(self):
        from diet_planner.views import _minutes
        cases = {30: 30, '30': 30, '30 minut': 30, '45 min': 45, '1 hodina': 60,
                 '1 hod 30 min': 90, '1,5 hodiny': 90, 'cca 20–25 minut': 25, 25.0: 25}
        for raw, expected in cases.items():
            self.assertEqual(_minutes(raw), expected, raw)

    def test_unreadable_is_none(self):
        from diet_planner.views import _minutes
        for raw in (None, '', 'rychle', -5, True, [], '0 minut'):
            self.assertIsNone(_minutes(raw), raw)


class GeneratedRecipeWithTextTimeTest(TestCase):
    def setUp(self):
        user = User.objects.create(username='cook')
        self.goal = DietaryGoal.objects.create(
            user=user, prompt='Týden večeří pro 2', country='CZ', currency='CZK',
            language_code='cs', dinners=1)
        ident = f'{self.goal.id}:dinner:0'
        DietaryPlan.objects.create(dietary_goal=self.goal, currency='CZK', days=[], meals=[{
            'slot': 'dinner', 'index': 0, 'meal_identifier': ident, 'name': 'Kuřecí nudličky',
            'description': 'Rychlá večeře', 'preparation_time': '30 minut',
            'ingredients': [{'name': 'kuřecí prsa', 'quantity': 200, 'unit': 'g'}],
            'nutritional_info': {'calories': 500},
        }])
        self.url = f'/api/recipes/{ident}/'
        self.client = APIClient()
        self.client.force_authenticate(user=user)

    @patch('diet_planner.llm_service.GeminiService')
    def test_opens_and_stores_the_minutes(self, gemini):
        gemini.return_value.generate_recipe_instructions.return_value = STEPS
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        self.assertEqual(Recipe.objects.get(dietary_goal=self.goal).preparation_time, 30)
