"""Allergen gate (KAN-2325, owner review 2026-12-27).

Before this, `eligible_recipes_for_slot` filtered by diet tags and facets only:
"syn má alergii na ořechy" resolved to nuts, yet a recipe with "vlašské ořechy"
stayed eligible. Ingredient names below are real ones from the corpus
(canonical_ingredients.yaml aliases).
"""
from types import SimpleNamespace

from django.test import SimpleTestCase

from diet_planner.services.allergens import (
    allergens_for_goal, allergy_notes, ingredient_allergens, is_safe, meal_allergens,
    recipe_allergens,
)
from diet_planner.services.priloha import SIDES, pick_side
from diet_planner.services.recipe_retrieval import eligible_recipes_for_slot


def ing(name, canonical=''):
    return {'name': name, 'canonical': canonical, 'quantity': 1, 'unit': 'g'}


def recipe(rid, *ingredients, title='Recept', tags=(), sides=()):
    """A CuratedRecipe stand-in that passes every non-allergen gate."""
    return SimpleNamespace(
        id=rid, name_cs=title, ingredients=list(ingredients), dietary_tags=list(tags),
        meal_types=['dinner'], dish_role='main', dish_family='', cuisine='',
        shopping_difficulty='common', side_options=list(sides),
        is_catalog_mapped=lambda: True,
    )


def goal(prompt='', restrictions='', profile_allergies=None):
    prefs = {'allergies': profile_allergies} if profile_allergies else {}
    return SimpleNamespace(
        prompt=prompt, dietary_restrictions=restrictions, derived_dietary_tags='',
        user=SimpleNamespace(profile=SimpleNamespace(dietary_preferences=prefs)),
    )


class IngredientAllergenTest(SimpleTestCase):
    def test_real_names_are_recognised(self):
        cases = {
            'vlašské ořechy': {'nuts'}, 'kešu oříšky': {'nuts'}, 'mandlové lupínky': {'nuts'},
            'lískové oříšky': {'nuts'}, 'piniové oříšky': {'nuts'}, 'bazalkové pesto': {'nuts'},
            'pekanové ořechy': {'nuts'}, 'arašídové máslo': {'peanut'},
            'burské oříšky': {'peanut', 'nuts'}, 'uzené tofu': {'soy'},
            'sezamová semínka': {'sesame'}, 'tahini pasta': {'sesame'}, 'hummus': {'sesame'},
            'Sezamový olej': {'sesame'}, 'vajíčka': {'egg'}, 'vaječné žloutky': {'egg'},
            'majonéza': {'egg'}, 'tatarská omáčka': {'egg'}, 'houskový knedlík': {'egg', 'gluten'},
            'losos filé': {'fish'}, 'tuňák v konzervě': {'fish'}, 'treska filé': {'fish'},
            'sardelové filety': {'fish'}, 'Rybí omáčka': {'fish'}, 'pstruh duhový': {'fish'},
            'worcesterská omáčka': {'fish'}, 'krevety loupané': {'shellfish'},
            'Ústřicová omáčka': {'shellfish'}, 'polohrubá mouka': {'gluten'},
            'strouhanka': {'gluten'}, 'špagety': {'gluten'}, 'kuskus': {'gluten'},
        }
        for name, expected in cases.items():
            self.assertTrue(expected <= ingredient_allergens(ing(name)), name)

    def test_canonical_alone_is_enough(self):
        self.assertIn('nuts', ingredient_allergens(ing('ořechy na posypání', 'walnuts')))
        self.assertIn('fish', ingredient_allergens(ing('omáčka', 'worcestershire-sauce')))
        self.assertIn('shellfish', ingredient_allergens(ing('pasta', 'red-curry-paste')))

    def test_look_alikes_are_not_allergens(self):
        for name in ('Muškátový oříšek', 'rybíz', 'kapary', 'kokosové mléko',
                     'bílkovinný prášek', 'rýžové nudle', 'bezlepková mouka',
                     'kukuřičné tortilly', 'brambory'):
            self.assertEqual(ingredient_allergens(ing(name)), set(), name)

    def test_without_diacritics(self):
        self.assertIn('nuts', ingredient_allergens(ing('vlasske orechy')))
        self.assertIn('nuts', ingredient_allergens(ing('pistácie')))


class RecipeSafetyTest(SimpleTestCase):
    def test_walnut_recipe_is_unsafe_for_nuts(self):
        r = recipe(1, ing('kuřecí prsa', 'chicken-breast'), ing('vlašské ořechy', 'walnuts'))
        self.assertEqual(recipe_allergens(r), {'nuts'})
        self.assertFalse(is_safe(r, {'nuts'}))
        self.assertTrue(is_safe(r, {'fish'}))

    def test_the_title_counts_too(self):
        self.assertFalse(is_safe(recipe(1, ing('rýže'), title='Rybí polévka'), {'fish'}))

    def test_gluten_also_needs_the_gluten_free_tag(self):
        plain = recipe(1, ing('brambory', 'potatoes'))
        self.assertFalse(is_safe(plain, {'gluten'}))
        self.assertTrue(is_safe(recipe(2, ing('brambory', 'potatoes'), tags=['gluten_free']), {'gluten'}))
        tagged_but_wheat = recipe(3, ing('polohrubá mouka', 'plain-flour'), tags=['gluten_free'])
        self.assertFalse(is_safe(tagged_but_wheat, {'gluten'}))

    def test_generated_meal_dict(self):
        meal = {'name': 'Salát', 'ingredients': [{'name': 'kešu ořechy'}, {'name': 'rajčata'}]}
        self.assertEqual(meal_allergens(meal), {'nuts'})


class PeanutCountsAsNutTest(SimpleTestCase):
    """QA 2026-12-30 on prod: a nut-allergy plan accepted "Misky s mangem,
    křupavým tofu a arašídovou omáčkou". Peanuts are legumes, but people with a
    nut allergy are told to avoid them too, so a nut allergy blocks peanuts."""

    PEANUT_BOWL = recipe(
        353, ing('krémové arašídové máslo', 'peanut-butter'), ing('pražené arašídy', 'peanuts'),
        ing('tofu', 'tofu'), ing('mango'),
        title='Misky s mangem, křupavým tofu a arašídovou omáčkou')

    def test_the_prod_peanut_bowl_is_unsafe_for_a_nut_allergy(self):
        self.assertFalse(is_safe(self.PEANUT_BOWL, {'nuts'}))

    def test_each_peanut_line_alone_is_unsafe_for_nuts(self):
        for line in (ing('arašídové máslo'), ing('pražené arašídy'), ing('', 'peanuts'),
                     ing('', 'peanut-butter'), ing('burské oříšky')):
            self.assertFalse(is_safe(recipe(1, line), {'nuts'}), line)

    def test_the_title_alone_is_enough(self):
        self.assertFalse(is_safe(recipe(1, title='Kuře s arašídovou omáčkou'), {'nuts'}))

    def test_a_generated_meal_with_peanuts_is_a_nut_meal(self):
        meal = {'name': 'Satay', 'ingredients': [{'name': 'arašídy', 'quantity': 50}]}
        self.assertIn('nuts', meal_allergens(meal))

    def test_the_gate_drops_it_for_a_nut_allergy(self):
        safe = recipe(2, ing('kuřecí prsa'))
        kept = eligible_recipes_for_slot('dinner', set(), pool=[self.PEANUT_BOWL, safe],
                                         allergens={'nuts'})
        self.assertEqual([r.id for r in kept], [2])

    def test_a_peanut_allergy_still_blocks_peanuts(self):
        self.assertFalse(is_safe(self.PEANUT_BOWL, {'peanut'}))


class GateTest(SimpleTestCase):
    def test_eligible_drops_recipes_with_the_allergen(self):
        safe = recipe(1, ing('kuřecí prsa', 'chicken-breast'))
        nutty = recipe(2, ing('vlašské ořechy', 'walnuts'))
        out = eligible_recipes_for_slot('dinner', set(), pool=[safe, nutty], allergens={'nuts'})
        self.assertEqual([r.id for r in out], [1])

    def test_nothing_safe_left_is_empty_not_relaxed(self):
        nutty = recipe(2, ing('vlašské ořechy', 'walnuts'))
        for kw in ({}, {'enforce_roles': False}, {'enforce_mapping': False}):
            self.assertEqual(eligible_recipes_for_slot(
                'dinner', set(), pool=[nutty], allergens={'nuts'}, **kw), [])

    def test_allergens_must_be_passed(self):
        # Every caller has to decide; forgetting is a TypeError, not a silent pass.
        with self.assertRaises(TypeError):
            eligible_recipes_for_slot('dinner', set(), pool=[])

    def test_side_with_the_allergen_is_skipped(self):
        r = recipe(1, ing('guláš'), sides=['knedlik', 'brambory'])
        self.assertEqual(pick_side(r, set(), allergens={'egg'}), SIDES['brambory'])
        self.assertEqual(pick_side(r, set(), allergens=set()), SIDES['knedlik'])
        self.assertIsNone(pick_side(recipe(2, sides=['chleb']), set(), allergens={'gluten'}))


class GoalAllergensTest(SimpleTestCase):
    def test_from_the_prompt(self):
        self.assertEqual(allergens_for_goal(goal('Oběd pro 4, syn má alergii na ořechy')), {'nuts'})
        self.assertEqual(allergens_for_goal(goal('dcera nesmi orechy')), {'nuts'})

    def test_from_the_restrictions_field_and_profile(self):
        self.assertEqual(allergens_for_goal(goal(restrictions='alergie na sezam')), {'sesame'})
        self.assertEqual(allergens_for_goal(goal(profile_allergies=['eggs', 'fish', 'none'])),
                         {'egg', 'fish'})

    def test_plain_dislike_is_not_blocked(self):
        self.assertEqual(allergens_for_goal(goal('4 večeře, bez ryb')), set())

    def test_none_for_a_goal_without_profile(self):
        self.assertEqual(allergens_for_goal(SimpleNamespace(prompt='alergie na vejce')), {'egg'})


class AllergyNotesTest(SimpleTestCase):
    def test_recognised_allergies_still_ask_to_check(self):
        self.assertEqual(allergy_notes({'nuts'}, set()),
                         ['Hlídáme: ořechy. Přesto zkontroluj složení.'])

    def test_several_in_a_stable_order(self):
        self.assertEqual(allergy_notes({'sesame', 'nuts'}, set()),
                         ['Hlídáme: ořechy, sezam. Přesto zkontroluj složení.'])

    def test_unhandled_and_unclear(self):
        self.assertEqual(allergy_notes(set(), {'kiwi'}), [
            'Alergii na kiwi neumíme ohlídat. Zkontroluj prosím suroviny u každého receptu.'])
        self.assertEqual(allergy_notes(set(), {'unclear'}), [
            'Nevíme jistě, na co je alergie. Zkontroluj prosím suroviny u každého receptu.'])

    def test_no_allergy_no_note(self):
        self.assertEqual(allergy_notes(set(), set()), [])


# --- end to end, with real database rows -----------------------------------
from unittest.mock import MagicMock, patch  # noqa: E402

from django.contrib.auth.models import User  # noqa: E402
from django.test import TestCase  # noqa: E402
from django.urls import reverse  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402

from diet_planner.models import DietaryGoal, DietaryPlan  # noqa: E402
from diet_planner.services import recipe_retrieval as rr  # noqa: E402
from diet_planner.services.meal_pool import build_meal_pool  # noqa: E402
from diet_planner.services.prompt_facets import PromptFacets  # noqa: E402
from diet_planner.services.recipe_retrieval import scale_recipe_to_meal  # noqa: E402
from diet_planner.tests.test_recipe_replace import make_recipe  # noqa: E402

NUT_PROMPT = 'Večeře pro 4, syn má alergii na ořechy'
WALNUTS = {'name': 'vlašské ořechy', 'quantity': 40, 'unit': 'g', 'canonical': 'walnuts'}
CHICKEN = {'name': 'kuřecí prsa', 'quantity': 150, 'unit': 'g', 'canonical': 'chicken-breast'}


class NutAllergyPlanTest(TestCase):
    """The owner's repro: nuts resolved, yet "vlašské ořechy" stayed eligible."""

    def setUp(self):
        self.user = User.objects.create_user('alergie', password='x')
        self.nutty = make_recipe(name_cs='Kuře s ořechovou krustou', meal_types=['dinner'],
                                 dish_role='main', dish_family='a', ingredients=[CHICKEN, WALNUTS])
        self.safe = make_recipe(name_cs='Kuře na paprice', meal_types=['dinner'],
                                dish_role='main', dish_family='b', ingredients=[CHICKEN])
        patcher = patch('diet_planner.services.meal_pool.extract_prompt_facets',
                        return_value=PromptFacets())
        patcher.start()
        self.addCleanup(patcher.stop)

    def _goal(self, prompt=NUT_PROMPT, **kw):
        return DietaryGoal.objects.create(user=self.user, prompt=prompt, country='CZ',
                                          language_code='cs', **kw)

    def test_pool_never_serves_the_walnut_recipe(self):
        out = rr.select_recipes_for_pool(self._goal(dinners=2))
        self.assertEqual([m['recipe'].id for m in out['meals']], [self.safe.id])
        self.assertIn('no_eligible_recipes', [g['reason'] for g in out['gaps']])

    def test_a_pinned_walnut_recipe_is_dropped_too(self):
        out = rr.select_recipes_for_pool(self._goal(dinners=1, pinned_recipe_ids=[self.nutty.id]))
        self.assertEqual([m['recipe'].id for m in out['meals']], [self.safe.id])

    def test_without_the_allergy_both_are_served(self):
        out = rr.select_recipes_for_pool(self._goal(prompt='Večeře pro 4', dinners=2))
        self.assertEqual({m['recipe'].id for m in out['meals']}, {self.safe.id, self.nutty.id})

    def test_gemini_meal_with_nuts_becomes_a_shortfall(self):
        llm = MagicMock()
        llm.generate_slot_meal.return_value = {
            'meal': {'name': 'Salát s pistáciemi', 'ingredients': [{'name': 'pistácie'}],
                     'nutritional_info': {'calories': 400}},
            'input_tokens': 1, 'output_tokens': 1, 'total_tokens': 2}
        result = build_meal_pool(self._goal(dinners=2), llm=llm)
        self.assertEqual([m.get('curated_recipe_id') for m in result.meals], [self.safe.id])
        self.assertEqual(result.grounding_debug['shortfall'], {'dinner': 1})
        self.assertIn('allergen', result.grounding_debug['shortfall_reasons'].values())


class NutAllergySwapTest(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='swap')
        self.goal = DietaryGoal.objects.create(user=self.user, prompt=NUT_PROMPT, country='CZ',
                                               currency='CZK', language_code='cs', dinners=1)
        self.current = make_recipe(name_cs='Kuře na paprice', meal_types=['dinner'],
                                   dish_role='main', dish_family='b', ingredients=[CHICKEN])
        self.nutty = make_recipe(name_cs='Kuře s ořechovou krustou', meal_types=['dinner'],
                                 dish_role='main', dish_family='a', ingredients=[CHICKEN, WALNUTS])
        meal = scale_recipe_to_meal(self.current)
        self.ident = f'{self.goal.id}:dinner:0'
        meal.update({'slot': 'dinner', 'index': 0, 'meal_identifier': self.ident})
        self.plan = DietaryPlan.objects.create(dietary_goal=self.goal, currency='CZK', days=[],
                                               meals=[meal])
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_replace_finds_no_safe_alternative_and_says_so(self):
        url = reverse('diet_planner:recipe-replace', kwargs={'meal_identifier': self.ident})
        resp = self.client.post(url, {'hint': ''}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertFalse(resp.json()['data']['replaced'], resp.content)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.meals[0]['curated_recipe_id'], self.current.id)

    def test_refine_accept_refuses_a_walnut_recipe_id(self):
        url = reverse('diet_planner:recipe-refine', kwargs={'meal_identifier': self.ident})
        resp = self.client.post(url, {'accept': self.nutty.id}, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)

    def test_refine_accept_refuses_when_the_allergy_was_said_in_the_chat(self):
        self.goal.prompt = 'Večeře pro 4'
        self.goal.save()
        url = reverse('diet_planner:recipe-refine', kwargs={'meal_identifier': self.ident})
        said = [{'role': 'user', 'text': 'dcera nesmí ořechy'}]
        resp = self.client.post(url, {'accept': self.nutty.id, 'messages': said}, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        resp = self.client.post(url, {'accept': self.nutty.id}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)  # no allergy anywhere: allowed
