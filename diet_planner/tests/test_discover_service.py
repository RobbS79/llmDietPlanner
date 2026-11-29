import threading
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from diet_planner.models import CuratedRecipe
from diet_planner.services import discover as discover_mod
from diet_planner.services.discover import discover, understood_labels
from diet_planner.services.discover_guard import _today
from diet_planner.services.prompt_facets import PromptFacets


def _recipe(slug, name, ingredients, **kw):
    d = dict(slug=slug, name_cs=name, meal_types=['lunch', 'dinner'], dish_role='main',
             ingredients=[{'name': n, 'canonical': c} for n, c in ingredients],
             instructions=['x'], source_url=f'https://e.com/{slug}', source_name='E',
             status=CuratedRecipe.Status.PUBLISHED, prep_time=10, cook_time=10)
    d.update(kw)
    return CuratedRecipe.objects.create(**d)


class DiscoverServiceTest(TestCase):
    def setUp(self):
        self.chicken = _recipe('kure', 'Kuře s rýží', [('kuřecí prsa', 'chicken-breast'), ('rýže', 'rice')])
        self.lentil = _recipe('cocka', 'Čočkový guláš', [('čočka', 'lentils'), ('cibule', 'onion')],
                              dietary_tags=['vegetarian'])
        self.pork = _recipe('rizek', 'Vepřový řízek', [('vepřová kýta', 'pork-leg')], cook_time=50)
        _recipe('side', 'Rýže', [('rýže', 'rice')], dish_role='side')  # never a main

    def _gen(self, payload):
        return lambda system, user: payload

    def test_wanted_ingredient_is_exact_and_first(self):
        out = discover('co uvařit z kuřecích prsou', 0, llm_allowed=True,
                       generate=self._gen('{"wanted_ingredients": ["kuřecí prsa"]}'))
        self.assertTrue(out['exact'])
        self.assertFalse(out['fallback'])
        self.assertEqual(out['recipes'][0].id, self.chicken.id)
        self.assertIn('kuřecí prsa', out['understood'])

    def test_inflected_ingredient_reading_still_matches(self):
        # QA 2026-11-29: the LLM sometimes reads "kuřecích prsou" as the
        # singular "kuřecí prso" (or keeps the case form); that matched no
        # recipe, so the page offered salmon for a chicken-breast search.
        for reading in ('kuřecí prso', 'kuřecích prsou', 'kuřecí prsíčko'):
            with self.subTest(reading=reading):
                out = discover('něco rychlého z kuřecích prsou', 0, llm_allowed=True,
                               generate=self._gen('{"wanted_ingredients": ["%s"]}' % reading))
                self.assertTrue(out['exact'])
                self.assertEqual(out['recipes'][0].id, self.chicken.id)

    def test_vegetarian_rule_is_a_hard_gate(self):
        out = discover('bez masa', 0, llm_allowed=True,
                       generate=self._gen('{"dietary": ["vegetarian"]}'))
        self.assertEqual([r.id for r in out['recipes']], [self.lentil.id])

    def test_time_limit_excludes_slow_dishes(self):
        out = discover('do 30 minut', 0, llm_allowed=True,
                       generate=self._gen('{"max_time_minutes": 30}'))
        self.assertNotIn(self.pork.id, [r.id for r in out['recipes']])

    def test_no_match_returns_nearest_not_exact(self):
        out = discover('chci kachnu', 0, llm_allowed=True,
                       generate=self._gen('{"wanted_ingredients": ["kachna"]}'))
        self.assertFalse(out['exact'])
        self.assertTrue(out['recipes'])

    def test_sides_never_appear(self):
        out = discover('rýže', 0, llm_allowed=False)
        self.assertNotIn('Rýže', [r.name_cs for r in out['recipes']])

    def test_text_fallback_when_llm_not_allowed(self):
        out = discover('kuřecí prsa', 0, llm_allowed=False)
        self.assertTrue(out['fallback'])
        self.assertEqual(out['recipes'][0].id, self.chicken.id)

    def test_text_fallback_matches_czech_case_forms(self):
        # Prod 2026-11-29: with no LLM read, "kuřecí prso" compared 5-letter
        # prefixes ("prso" vs "prsa") and offered salmon.
        for q in ('kuřecí prso', 'kuřecích prsou', 'kureci prsicka'):
            with self.subTest(q=q):
                out = discover(q, 0, llm_allowed=False)
                self.assertTrue(out['fallback'])
                self.assertTrue(out['exact'])
                self.assertEqual(out['recipes'][0].id, self.chicken.id)

    def test_llm_failure_falls_back(self):
        def boom(system, user):
            raise TimeoutError('slow')
        out = discover('kuřecí prsa', 0, llm_allowed=True, generate=boom)
        self.assertTrue(out['fallback'])

    def test_paging(self):
        out = discover('', 0, llm_allowed=False, page_size=2)
        self.assertEqual(len(out['recipes']), 2)
        self.assertTrue(out['has_more'])

    def test_understood_labels_are_czech(self):
        f = PromptFacets(dietary={'vegetarian'}, max_time_minutes=30, emphases={'low_carb'},
                         styles={'meal_prep'})
        self.assertEqual(understood_labels(f),
                         ['bez masa', 'do 30 minut', 'méně sacharidů', 'do krabiček'])

    def test_filler_only_text_query_is_not_exact(self):
        out = discover('chci něco uvařit', 0, llm_allowed=False)
        self.assertFalse(out['exact'])
        self.assertTrue(out['recipes'])

    def test_text_fallback_keeps_a_typed_meatless_rule(self):
        # LLM down or slow: the keyword fallback must still apply "bez masa",
        # never return the chicken and pork mains.
        out = discover('bez masa', 0, llm_allowed=False)
        self.assertTrue(out['fallback'])
        self.assertEqual([r.id for r in out['recipes']], [self.lentil.id])

    def test_text_fallback_lighter_query_caps_kcal_per_portion(self):
        # "lehčí jídla na hubnutí" must not offer 1000 kcal dishes.
        heavy = _recipe('tezke', 'Těžké jídlo', [('vepřová kýta', 'pork-leg')],
                        base_servings=2, base_nutrition={'calories': 2000})
        light = _recipe('lehke', 'Lehké jídlo', [('čočka', 'lentils')],
                        base_servings=2, base_nutrition={'calories': 1000})
        out = discover('lehčí jídla na hubnutí', 0, llm_allowed=False)
        ids = [r.id for r in out['recipes']]
        self.assertNotIn(heavy.id, ids)
        self.assertIn(light.id, ids)

    def test_text_fallback_with_typed_rule_and_no_match_is_empty(self):
        out = discover('bez masa kachna', 0, llm_allowed=False)
        self.assertNotIn(self.chicken.id, [r.id for r in out['recipes']])
        self.assertNotIn(self.pork.id, [r.id for r in out['recipes']])

    def test_typed_meatless_rule_holds_when_llm_reads_it_as_an_avoided_ingredient(self):
        # QA 2026-11-29: the LLM sometimes reads "bez masa" as avoiding the
        # ingredient "maso" instead of the vegetarian rule. No ingredient is
        # named "maso", so fish (and meat stock) slipped through. The rule the
        # user typed must hold however the LLM reads it.
        salmon = _recipe('losos', 'Losos pečený v alobalu', [('losos', 'salmon'), ('citron', 'lemon')])
        out = discover('něco bez masa k obědu', 0, llm_allowed=True,
                       generate=self._gen('{"avoided_ingredients": ["maso"]}'))
        self.assertFalse(out['fallback'])
        ids = [r.id for r in out['recipes']]
        self.assertNotIn(salmon.id, ids)
        self.assertEqual(ids, [self.lentil.id])
        self.assertIn('bez masa', out['understood'])

    def test_dietary_rule_survives_no_exact_fallback(self):
        # Nothing vegetarian fits 5 minutes: the nearest list may relax the
        # time limit, never the dietary rule.
        out = discover('bez masa do 5 minut', 0, llm_allowed=True,
                       generate=self._gen('{"dietary": ["vegetarian"], "max_time_minutes": 5}'))
        self.assertFalse(out['exact'])
        self.assertEqual([r.id for r in out['recipes']], [self.lentil.id])


class DiscoverQueriesTest(TestCase):
    """C2: the avoided-ingredient matcher is built once per discover() call."""

    def _mains(self, n, offset=0):
        for i in range(n):
            _recipe(f'm{offset + i}', f'Jídlo {offset + i}', [('brambory', 'potato')])

    def _count(self):
        gen = lambda system, user: '{"avoided_ingredients": ["houby"]}'  # noqa: E731
        with CaptureQueriesContext(connection) as ctx:
            out = discover('nechci houby prosím', 0, llm_allowed=True, generate=gen)
        self.assertIn('bez: houby', out['understood'])
        return len(ctx.captured_queries)

    def test_query_count_does_not_grow_with_mains(self):
        cache.clear()
        self._mains(3)
        small = self._count()
        self._mains(9, offset=3)
        self.assertEqual(self._count(), small)


class DiscoverOutputTest(TestCase):
    def setUp(self):
        cache.clear()
        self.a = _recipe('a', 'Kuře', [('kuřecí prsa', 'chicken-breast')])
        self.b = _recipe('b', 'Čočka', [('čočka', 'lentils')])

    def test_ranked_ids_cover_every_page(self):
        out = discover('', 0, llm_allowed=False, page_size=1)
        self.assertEqual(sorted(out['ranked_ids']), sorted([self.a.id, self.b.id]))
        self.assertEqual(out['ranked_ids'][0], out['recipes'][0].id)

    def test_medical_note_for_diabetes_queries(self):
        for q in ('jídla při cukrovce', 'DIABETIK', 'bez inzulínu'):
            self.assertTrue(discover(q, 0, llm_allowed=False)['medical_note'], q)
        self.assertFalse(discover('kuře', 0, llm_allowed=False)['medical_note'])

    def test_each_real_llm_call_takes_a_budget_slot(self):
        calls = []

        def empty(system, user):
            calls.append(1)
            return '{}'
        out = discover('něco dobrého na večer', 0, llm_allowed=True, generate=empty)
        self.assertEqual(len(calls), 2)
        self.assertEqual(cache.get(f'discover:llm:{_today()}'), 2)
        self.assertTrue(out['fallback'])

    def test_spent_budget_skips_the_llm_and_falls_back(self):
        calls = []
        with mock.patch.object(discover_mod, 'take_llm_slot', return_value=False):
            out = discover('kuřecí prsa', 0, llm_allowed=True,
                           generate=lambda s, u: calls.append(1) or '{"wanted_ingredients": ["x"]}')
        self.assertEqual(calls, [])
        self.assertTrue(out['fallback'])
        self.assertEqual(out['recipes'][0].id, self.a.id)

    def test_spent_budget_spawns_no_thread_and_never_generates(self):
        generate = mock.Mock(return_value='{}')
        with mock.patch.object(discover_mod, 'take_llm_slot', return_value=False), \
                mock.patch.object(discover_mod.concurrent.futures, 'ThreadPoolExecutor') as pool:
            out = discover('kuřecí prsa', 0, llm_allowed=True, generate=generate)
        generate.assert_not_called()
        pool.assert_not_called()
        self.assertTrue(out['fallback'])

    def test_first_slot_is_taken_in_the_calling_thread(self):
        threads = []

        def record():
            threads.append(threading.current_thread())
            return True
        with mock.patch.object(discover_mod, 'take_llm_slot', side_effect=record):
            discover('něco dobrého na večer', 0, llm_allowed=True,
                     generate=lambda s, u: '{"wanted_ingredients": ["čočka"]}')
        self.assertEqual(threads, [threading.current_thread()])

    def test_default_generate_is_the_wrapped_one(self):
        with mock.patch('diet_planner.services.prompt_facets._default_generate',
                        return_value='{"wanted_ingredients": ["čočka"]}') as gen:
            out = discover('čočka', 0, llm_allowed=True)
        gen.assert_called_once()
        self.assertFalse(out['fallback'])
        self.assertEqual(cache.get(f'discover:llm:{_today()}'), 1)
