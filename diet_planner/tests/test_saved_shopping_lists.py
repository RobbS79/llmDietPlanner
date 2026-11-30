"""Saved shopping lists can be read back (journey audit 2026-11-30).

They were write-only: the frontend saved lists but no page showed them, while
the paid tiers sell unlimited saved lists. The list endpoint now carries the
recipe names and images a page needs, and one list has its own URL.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from diet_planner.models import CuratedRecipe, SavedShoppingList


def _recipe(slug, name, status=CuratedRecipe.Status.PUBLISHED):
    return CuratedRecipe.objects.create(
        slug=slug, name_cs=name, meal_types=['dinner'], dish_role='main', base_servings=1,
        ingredients=[{'name': 'x', 'canonical': 'x', 'quantity': 100, 'unit': 'g'}],
        instructions=['x'], source_url='https://e.com', source_name='E',
        status=status, prep_time=5, cook_time=10)


class SavedShoppingListReadTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create(username='u')
        self.other = get_user_model().objects.create(username='o')
        self.a = _recipe('a', 'Kuře s rýží')
        self.b = _recipe('b', 'Čočková polévka')
        self.gone = _recipe('g', 'Stažený recept', status=CuratedRecipe.Status.DRAFT)
        self.saved = SavedShoppingList.objects.create(
            user=self.user, recipe_ids=[self.b.id, self.gone.id, self.a.id], people=3,
            at_home=['x|g'], query='něco s kuřetem')

    def test_listing_names_the_recipes_in_saved_order(self):
        self.client.force_authenticate(self.user)
        lists = self.client.get('/api/shopping-lists/').json()['data']['lists']
        self.assertEqual(len(lists), 1)
        recipes = lists[0]['recipes']
        # Unpublished recipes drop out; the rest keep the order they were saved in.
        self.assertEqual([r['id'] for r in recipes], [self.b.id, self.a.id])
        self.assertEqual(recipes[0]['name'], 'Čočková polévka')
        self.assertIn('image_url', recipes[0])

    def test_one_list_has_its_own_url(self):
        self.client.force_authenticate(self.user)
        resp = self.client.get(f'/api/shopping-lists/{self.saved.id}/')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()['data']
        self.assertEqual(data['id'], self.saved.id)
        self.assertEqual(data['recipe_ids'], [self.b.id, self.a.id])
        self.assertEqual(data['people'], 3)
        self.assertEqual(data['at_home'], ['x|g'])
        self.assertEqual(data['query'], 'něco s kuřetem')

    def test_someone_elses_list_is_not_found(self):
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f'/api/shopping-lists/{self.saved.id}/').status_code, 404)

    def test_one_list_needs_login(self):
        self.assertEqual(self.client.get(f'/api/shopping-lists/{self.saved.id}/').status_code, 401)
