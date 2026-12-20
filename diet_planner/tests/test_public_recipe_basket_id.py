"""Public recipe page can add its dish to the shopping list (site journey audit
2026-11-30, finding 4): the detail payload carries the search-collection id."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from diet_planner.models import CuratedRecipe, DietaryGoal, Recipe

INSTRUCTIONS = ['Nakrájejte zeleninu a opečte ji na oleji dozlatova.'] * 3


class PublicRecipeBasketIdTest(TestCase):
    def setUp(self):
        user = get_user_model().objects.create(username='chef')
        goal = DietaryGoal.objects.create(user=user, prompt='týden', num_days=1,
                                          country='CZ', currency='CZK', language_code='cs')
        self.recipe = Recipe.objects.create(
            meal_identifier='g:1:dinner:0', dietary_goal=goal, name='Kari čočková polévka',
            servings=2, instructions=INSTRUCTIONS, is_public=True,
            ingredients=[{'name': 'čočka', 'quantity': 200, 'unit': 'g'}],
            curated_recipe_slug='kari-cockova-polevka')
        self.client = APIClient()

    def _curated(self, status):
        return CuratedRecipe.objects.create(
            slug='kari-cockova-polevka', name_cs='Kari čočková polévka', meal_types=['dinner'],
            ingredients=[], instructions=[], source_url='https://example.com/x', source_name='Ex',
            status=status)

    def _get(self):
        return self.client.get(f'/api/recipes/public/{self.recipe.pk}/').data['data']

    def test_carries_the_published_collection_id(self):
        curated = self._curated(CuratedRecipe.Status.PUBLISHED)
        self.assertEqual(self._get()['basket_recipe_id'], curated.pk)

    def test_none_when_the_collection_recipe_is_not_published(self):
        self._curated(CuratedRecipe.Status.DRAFT)
        self.assertIsNone(self._get()['basket_recipe_id'])

    def test_none_for_a_recipe_without_a_collection_source(self):
        self.recipe.curated_recipe_slug = ''
        self.recipe.save()
        self.assertIsNone(self._get()['basket_recipe_id'])
