"""The fixed příloha table and its data dependencies."""
from pathlib import Path

import yaml
from django.conf import settings
from django.test import TestCase
from django.utils.text import slugify

DATA = Path(settings.BASE_DIR) / 'diet_planner' / 'data'


def canonical_slugs():
    with open(DATA / 'canonical_ingredients.yaml', encoding='utf-8') as fh:
        return {slugify(e['name']) for e in yaml.safe_load(fh)}


def price_book_slugs():
    with open(DATA / 'canonical_prices.yaml', encoding='utf-8') as fh:
        book = yaml.safe_load(fh)
    return set((book.get('prices') or book).keys())


class BreadDumplingCanonicalTest(TestCase):
    def test_dictionary_has_bread_dumpling(self):
        self.assertIn('bread-dumpling', canonical_slugs())

    def test_price_book_has_bread_dumpling(self):
        self.assertIn('bread-dumpling', price_book_slugs())

    def test_availability_has_bread_dumpling_common(self):
        with open(DATA / 'ingredient_availability.yaml', encoding='utf-8') as fh:
            rows = {r['slug']: r for r in yaml.safe_load(fh)}
        self.assertEqual(rows['bread-dumpling']['availability'], 'common')


from types import SimpleNamespace  # noqa: E402

from diet_planner.services.priloha import (  # noqa: E402
    SIDES, SIDE_KEYS, pick_side, side_ingredient, side_nutrition,
)


class SideTableTest(TestCase):
    def test_five_keys_in_spec_order(self):
        self.assertEqual(SIDE_KEYS, ('chleb', 'brambory', 'ryze', 'knedlik', 'testoviny'))

    def test_every_canonical_exists_in_dictionary_and_price_book(self):
        slugs = canonical_slugs()
        book = price_book_slugs()
        for side in SIDES.values():
            self.assertIn(side.canonical, slugs, side.key)
            self.assertIn(side.canonical, book, side.key)

    def test_every_row_is_complete(self):
        for side in SIDES.values():
            self.assertTrue(side.name_cs and side.with_cs and side.display, side.key)
            self.assertGreater(side.grams, 0)
            self.assertFalse(hasattr(side, 'calories'), 'nutrients live in the table, not the row')

    def test_dietary_breaks(self):
        self.assertIn('gluten_free', SIDES['chleb'].breaks_tags)
        self.assertIn('gluten_free', SIDES['knedlik'].breaks_tags)
        self.assertIn('vegan', SIDES['knedlik'].breaks_tags)
        self.assertIn('gluten_free', SIDES['testoviny'].breaks_tags)
        self.assertEqual(SIDES['brambory'].breaks_tags, frozenset())
        self.assertEqual(SIDES['ryze'].breaks_tags, frozenset())


class PickSideTest(TestCase):
    def _recipe(self, options):
        return SimpleNamespace(side_options=options)

    def test_first_option_wins(self):
        self.assertEqual(pick_side(self._recipe(['chleb', 'brambory']), set(), allergens=()).key, 'chleb')

    def test_dietary_break_skips_to_next(self):
        self.assertEqual(
            pick_side(self._recipe(['chleb', 'brambory']), {'gluten_free'}, allergens=()).key, 'brambory')

    def test_no_options_is_none(self):
        self.assertIsNone(pick_side(self._recipe([]), set(), allergens=()))
        self.assertIsNone(pick_side(self._recipe(None), set(), allergens=()))

    def test_no_fit_is_none(self):
        self.assertIsNone(pick_side(self._recipe(['chleb', 'knedlik']), {'gluten_free'}, allergens=()))

    def test_unknown_key_is_ignored(self):
        self.assertEqual(pick_side(self._recipe(['sushi', 'ryze']), set(), allergens=()).key, 'ryze')


class SideRenderTest(TestCase):
    def test_ingredient_scales_with_portions(self):
        ing = side_ingredient(SIDES['chleb'], portions=2)
        self.assertEqual(ing, {
            'name': 'chléb', 'quantity': 160.0, 'unit': 'g',
            'canonical': 'bread-loaf', 'catalog_id': None,
            'optional': False, 'role': 'side',
        })

    def test_nutrition_scales_with_portions(self):
        from diet_planner.services.nutrition_lookups import nutrition_table
        from diet_planner.tests.factories import make_canonical
        make_canonical('Rice basmati', kcal_per_100g=350, protein_per_100g=7,
                       carbs_per_100g=78, fat_per_100g=1)
        n = side_nutrition(SIDES['ryze'], portions=3, table=nutrition_table())
        self.assertEqual(n['calories'], 630.0)   # 60 g x 3 = 180 g
        self.assertEqual(n['carbs'], 140.4)

    def test_side_nutrition_computes_from_table(self):
        from diet_planner.services.nutrition_lookups import nutrition_table
        from diet_planner.tests.factories import make_canonical
        make_canonical('Bread loaf', kcal_per_100g=250, protein_per_100g=9,
                       carbs_per_100g=47, fat_per_100g=3)
        self.assertEqual(SIDES['chleb'].grams, 80)
        self.assertEqual(side_nutrition(SIDES['chleb'], portions=2, table=nutrition_table()),
                         {'calories': 400, 'protein': 14.4, 'carbs': 75.2, 'fat': 4.8})

    def test_side_without_nutrition_row_counts_zero(self):
        with self.assertLogs('diet_planner.services.priloha', level='INFO'):
            n = side_nutrition(SIDES['chleb'], portions=2, table={})
        self.assertEqual(n, {'calories': 0, 'protein': 0, 'carbs': 0, 'fat': 0})
