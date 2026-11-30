"""Plan -> shopping list (site journey audit 2026-11-30, finding 5): the plan
detail carries the search-collection ids of its dishes, so the plan page can
fill the same shopping list that search uses."""
from django.contrib.auth.models import User
from django.test import TestCase

from diet_planner.models import CuratedRecipe, DietaryGoal, Recipe
from diet_planner.serializers import DietaryGoalDetailSerializer

STEPS = ['Nakrájejte zeleninu a opečte ji na oleji dozlatova.'] * 3


def curated(slug, status=CuratedRecipe.Status.PUBLISHED):
    return CuratedRecipe.objects.create(slug=slug, name_cs=slug, meal_types=['dinner'], ingredients=[],
                                        instructions=[], source_url='https://example.com/x', source_name='Ex',
                                        status=status)


class PlanBasketIdsTest(TestCase):
    def setUp(self):
        user = User.objects.create_user('planner', password='x')
        self.goal = DietaryGoal.objects.create(user=user, prompt='týden', country='CZ', num_days=1)
        other = DietaryGoal.objects.create(user=user, prompt='jiný', country='CZ', num_days=1)
        self.a, self.b = curated('gulas'), curated('kulajda')
        curated('koncept', status=CuratedRecipe.Status.DRAFT)
        for ident, slug, goal in [(f'{self.goal.pk}:dinner:0', 'kulajda', self.goal),
                                  (f'{self.goal.pk}:dinner:1', 'gulas', self.goal),
                                  (f'{self.goal.pk}:lunch:0', 'gulas', self.goal),       # same dish twice
                                  (f'{self.goal.pk}:lunch:1', '', self.goal),            # LLM-made, no source
                                  (f'{self.goal.pk}:snack:0', 'koncept', self.goal),     # not published
                                  (f'{other.pk}:dinner:0', 'gulas', other)]:
            Recipe.objects.create(meal_identifier=ident, dietary_goal=goal, name=slug or 'x', servings=2,
                                  instructions=STEPS, ingredients=[], curated_recipe_slug=slug)

    def test_published_dishes_of_this_plan_once_each(self):
        ids = DietaryGoalDetailSerializer(self.goal).data['basket_recipe_ids']
        self.assertEqual(sorted(ids), sorted([self.a.pk, self.b.pk]))
        self.assertEqual(len(ids), 2)
