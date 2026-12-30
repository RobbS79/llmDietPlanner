from types import SimpleNamespace

from django.test import TestCase

from diet_planner.models import CuratedRecipe
from diet_planner.services.prompt_facets import PromptFacets
from diet_planner.services.recipe_retrieval import (
    published_cuisine_vocab,
    recipe_matches_facets,
)


def _recipe(**kw):
    defaults = dict(
        name_cs='Test', slug=kw.get('slug', 'test'),
        meal_types=['dinner'], cuisine='italian',
        dietary_tags=[], status=CuratedRecipe.Status.PUBLISHED,
        ingredients=[{'name': 'Chicken breast', 'canonical': 'chicken', 'quantity': 200, 'unit': 'g'}],
        instructions=[{'text': 'cook'}], base_nutrition={'calories': 500},
        source_url='https://example.com/r', source_name='Example',
    )
    defaults.update(kw)
    return CuratedRecipe.objects.create(**defaults)


class RecipeMatchesFacetsTest(TestCase):
    def test_empty_facets_match_everything(self):
        r = _recipe(slug='a')
        self.assertTrue(recipe_matches_facets(r, PromptFacets()))

    def test_cuisine_in_set_passes(self):
        r = _recipe(slug='b', cuisine='italian')
        self.assertTrue(recipe_matches_facets(r, PromptFacets(cuisines={'italian'})))

    def test_cuisine_not_in_set_blocked(self):
        r = _recipe(slug='c', cuisine='asian')
        self.assertFalse(recipe_matches_facets(r, PromptFacets(cuisines={'italian'})))

    def test_cuisineless_recipe_blocked_when_cuisine_demanded(self):
        r = _recipe(slug='d', cuisine='')
        self.assertFalse(recipe_matches_facets(r, PromptFacets(cuisines={'italian'})))

    def test_wanted_ingredient_hit_passes(self):
        r = _recipe(slug='e')  # has canonical 'chicken'
        self.assertTrue(recipe_matches_facets(r, PromptFacets(wanted_ingredients={'chicken'})))

    def test_wanted_ingredient_miss_no_longer_blocks(self):
        # Issue #47: wanted ingredients are preferences -> they rank, not gate.
        r = _recipe(slug='f')
        self.assertTrue(recipe_matches_facets(r, PromptFacets(wanted_ingredients={'tofu'})))

    def test_avoided_ingredient_present_blocked(self):
        r = _recipe(slug='g')  # name 'Chicken breast'
        self.assertFalse(recipe_matches_facets(r, PromptFacets(avoided_ingredients={'chicken'})))

    def test_published_cuisine_vocab_distinct_nonempty_lower(self):
        _recipe(slug='h', cuisine='Italian')
        _recipe(slug='i', cuisine='asian')
        _recipe(slug='j', cuisine='')
        self.assertEqual(published_cuisine_vocab(), ['asian', 'italian'])


from diet_planner.services.recipe_retrieval import (
    eligible_recipes_for_slot,
    score_recipe,
    select_recipes_for_pool,
)


class FacetSelectionTest(TestCase):
    def _goal(self, **kw):
        # Lightweight stand-in: select_recipes_for_pool only reads attributes.
        return SimpleNamespace(
            pk=1, dietary_restrictions=kw.get('dietary_restrictions'),
            breakfasts=0, lunches=0, dinners=1, small_meals=0, snacks=0,
        )

    def test_eligible_excludes_off_cuisine_when_facets_given(self):
        _recipe(slug='ital', cuisine='italian')
        _recipe(slug='asia', cuisine='asian')
        facets = PromptFacets(cuisines={'italian'})
        eligible = eligible_recipes_for_slot('dinner', set(), facets=facets, allergens=())
        slugs = {r.slug for r in eligible}
        self.assertEqual(slugs, {'ital'})

    def test_eligible_unconstrained_without_facets(self):
        _recipe(slug='ital2', cuisine='italian')
        _recipe(slug='asia2', cuisine='asian')
        eligible = eligible_recipes_for_slot('dinner', set(), allergens=())
        self.assertEqual(len({r.slug for r in eligible}), 2)

    def test_score_rewards_emphasis_match(self):
        plain = _recipe(slug='plain', dietary_tags=[])
        proteiny = _recipe(slug='prot', dietary_tags=['high_protein'])
        facets = PromptFacets(emphases={'high_protein'})
        s_plain = score_recipe(plain, used_recipe_ids=set(), used_cuisines=[], facets=facets)
        s_prot = score_recipe(proteiny, used_recipe_ids=set(), used_cuisines=[], facets=facets)
        self.assertGreater(s_prot, s_plain)

    def test_select_leaves_slot_uncovered_when_no_facet_match(self):
        _recipe(slug='only-asian', cuisine='asian')
        goal = self._goal()
        result = select_recipes_for_pool(goal, facets=PromptFacets(cuisines={'italian'}))
        self.assertEqual(result['coverage']['filled'], 0)        # nothing italian -> uncovered
        self.assertEqual(result['meals'], [])


from django.contrib.auth.models import User
from diet_planner.models import DietaryGoal, DietaryPlan


class GroundingDebugFieldTest(TestCase):
    def test_grounding_debug_persists(self):
        user = User.objects.create_user('gd', password='x')
        goal = DietaryGoal.objects.create(
            user=user, prompt='p', country='CZ', city='Prague', num_days=1,
        )
        plan = DietaryPlan.objects.create(
            dietary_goal=goal,
            grounding_debug={'facets': {'cuisines': ['italian']}, 'coverage': {'filled': 1, 'total': 1}},
        )
        plan.refresh_from_db()
        self.assertEqual(plan.grounding_debug['coverage']['filled'], 1)

    def test_grounding_debug_defaults_null(self):
        user = User.objects.create_user('gd2', password='x')
        goal = DietaryGoal.objects.create(
            user=user, prompt='p', country='CZ', city='Prague', num_days=1,
        )
        plan = DietaryPlan.objects.create(dietary_goal=goal)
        self.assertIsNone(plan.grounding_debug)


from django.test import SimpleTestCase

from diet_planner.services.recipe_retrieval import plan_time_budget


class PlanTimeBudgetTest(SimpleTestCase):
    """Read-back of the time limit the user stated in the plan prompt.

    Prod 2026-08-09 (goal 141): the prompt said "max 30 minut", the plan was
    generated under that cap — and then the chef chat offered 35, 45 and 90
    minute swaps, because `grounding_debug` was only ever WRITTEN. Every
    constraint the refine/replace path honoured had to be re-derived from the
    chat transcript, so a rule stated in the prompt silently stopped applying
    the moment the user opened the chat.
    """

    @staticmethod
    def _plan(debug):
        return SimpleNamespace(grounding_debug=debug)

    def test_reads_the_stated_limit_back(self):
        self.assertEqual(
            plan_time_budget(self._plan({'facets': {'max_time_minutes': 30}})), 30)

    def test_no_limit_stated_is_none(self):
        self.assertIsNone(
            plan_time_budget(self._plan({'facets': {'max_time_minutes': None}})))
        self.assertIsNone(plan_time_budget(self._plan({'facets': {}})))

    def test_missing_or_malformed_debug_never_raises(self):
        # Plans generated before grounding, or with a half-written blob, are
        # ordinary — they must read as "no limit", not blow up a swap.
        for debug in (None, {}, {'facets': None}, {'facets': 'nope'}, 'garbage'):
            self.assertIsNone(plan_time_budget(self._plan(debug)), msg=repr(debug))
        self.assertIsNone(plan_time_budget(None))

    def test_nonpositive_and_nonnumeric_limits_are_ignored(self):
        for bad in (0, -5, 'brzo', True, [30]):
            self.assertIsNone(
                plan_time_budget(self._plan({'facets': {'max_time_minutes': bad}})),
                msg=repr(bad))

    def test_numeric_string_limit_is_honoured(self):
        self.assertEqual(
            plan_time_budget(self._plan({'facets': {'max_time_minutes': '45'}})), 45)
