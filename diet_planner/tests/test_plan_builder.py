"""Plan builder (KAN-2325 step 1): a reading -> meals that hold a LIST of dishes.

Product decision 2026-12-27: normal = one main + its side per meal; one
vegetarian gets their own dish, the others keep theirs, the side is shared;
barbecue for 6 with one vegetarian = 2 meat/fish mains sharing 5 portions,
1 vegetarian main for 1, 2 sides or salads for all 6.
"""
from django.test import TestCase

from diet_planner.services.meal_locator import meal_dishes
from diet_planner.services.plan_builder import build_plan
from diet_planner.services.request_reader import DietNeed, RequestReading
from diet_planner.tests.test_recipe_replace import make_recipe

CHICKEN = {'name': 'kuřecí prsa', 'quantity': 150, 'unit': 'g', 'canonical': 'chicken-breast'}
PORK = {'name': 'vepřová panenka', 'quantity': 150, 'unit': 'g', 'canonical': 'pork-tenderloin'}
WALNUTS = {'name': 'vlašské ořechy', 'quantity': 30, 'unit': 'g', 'canonical': 'walnuts'}
TOMATO = {'name': 'rajčata', 'quantity': 150, 'unit': 'g', 'canonical': 'tomatoes'}
CAULI = {'name': 'květák', 'quantity': 250, 'unit': 'g', 'canonical': 'cauliflower'}
VEG = ['vegetarian']


def reading(**kw):
    base = dict(meals={'dinner': 1}, people=2, max_time_minutes=None)
    base.update(kw)
    return RequestReading(**base)


def ids(meal, role=None):
    return [d['recipe_id'] for d in meal['dishes'] if role is None or d['role'] == role]


def dish(meal, role):
    found = [d for d in meal['dishes'] if d['role'] == role]
    assert len(found) == 1, (role, meal['dishes'])
    return found[0]


class NormalMealsTest(TestCase):
    def setUp(self):
        for i in range(3):
            make_recipe(name_cs=f'Kuře po domácku {i}', meal_types=['dinner'], dish_role='main',
                        dish_family=f'kure{i}', ingredients=[CHICKEN], side_options=['ryze'])
        for i in range(3):
            make_recipe(name_cs=f'Zeleninové kari {i}', meal_types=['dinner'], dish_role='main',
                        dish_family=f'kari{i}', ingredients=[CAULI], dietary_tags=VEG,
                        side_options=['ryze'])

    def test_three_dinners_for_six_with_one_vegetarian(self):
        plan = build_plan(reading(meals={'dinner': 3}, people=6,
                                  diets=[DietNeed('vegetarian', 1)]))
        self.assertEqual(len(plan.meals), 3)
        for meal in plan.meals:
            main = dish(meal, 'main')
            if 'vegetarian' in main['dietary_tags']:
                self.assertEqual(main['people'], 6)  # a meatless main feeds everyone
                continue
            self.assertEqual(main['people'], 5)
            veg = dish(meal, 'diet_main')
            self.assertEqual((veg['people'], veg['diet']), (1, 'vegetarian'))
            self.assertIn('vegetarian', veg['dietary_tags'])
            side = dish(meal, 'side')
            self.assertEqual((side['side_key'], side['people']), ('ryze', 6))  # one rice for all
        every = [i for m in plan.meals for i in ids(m) if i]
        self.assertEqual(len(every), len(set(every)), 'a recipe repeats in the plan')

    def test_with_one_vegetarian_the_others_keep_a_meat_main(self):
        # "the others keep theirs": when meat mains exist, the group's main is one.
        for seed in range(4):
            plan = build_plan(reading(meals={'dinner': 3}, people=6,
                                      diets=[DietNeed('vegetarian', 1)]), seed=seed)
            for meal in plan.meals:
                self.assertNotIn('vegetarian', dish(meal, 'main')['dietary_tags'])
                self.assertEqual(dish(meal, 'diet_main')['people'], 1)

    def test_one_main_and_its_side_per_meal(self):
        plan = build_plan(reading(meals={'dinner': 2}, people=2))
        for meal in plan.meals:
            self.assertEqual([d['role'] for d in meal['dishes']], ['main', 'side'])
            self.assertEqual(dish(meal, 'main')['people'], 2)

    def test_vegetarian_for_everyone_makes_every_dish_vegetarian(self):
        plan = build_plan(reading(meals={'dinner': 2}, people=4, diets=[DietNeed('vegetarian')]))
        for meal in plan.meals:
            self.assertIn('vegetarian', dish(meal, 'main')['dietary_tags'])
            self.assertEqual(dish(meal, 'main')['people'], 4)

    def test_time_limit_is_respected(self):
        make_recipe(name_cs='Pomalé kuře', meal_types=['dinner'], dish_role='main',
                    dish_family='pomale', ingredients=[CHICKEN], prep_time=30, cook_time=90)
        plan = build_plan(reading(meals={'dinner': 5}, people=2, max_time_minutes=30))
        names = [dish(m, 'main')['name'] for m in plan.meals]
        self.assertNotIn('Pomalé kuře', names)

    def test_an_untagged_salad_is_never_the_main(self):
        from diet_planner.models import CuratedRecipe
        CuratedRecipe.objects.all().delete()
        make_recipe(name_cs='Rajčatový salát', meal_types=['dinner'], dish_role='',
                    dish_family='salat', ingredients=[TOMATO])
        kure = make_recipe(name_cs='Kuře po domácku', meal_types=['dinner'], dish_role='',
                           dish_family='kure', ingredients=[CHICKEN])
        for seed in range(5):
            meal = build_plan(reading(meals={'dinner': 1}, people=2), seed=seed).meals[0]
            self.assertEqual(dish(meal, 'main')['recipe_id'], kure.id)

    def test_top_level_meal_is_the_main_so_old_screens_still_work(self):
        meal = build_plan(reading(meals={'dinner': 1}, people=2)).meals[0]
        self.assertEqual(meal['curated_recipe_id'], dish(meal, 'main')['recipe_id'])
        self.assertEqual(meal['name'], dish(meal, 'main')['name'])
        self.assertEqual((meal['slot'], meal['index']), ('dinner', 0))


class NutAllergyTest(TestCase):
    def setUp(self):
        self.nutty = make_recipe(name_cs='Kuře s ořechy', meal_types=['dinner'], dish_role='main',
                                 dish_family='a', ingredients=[CHICKEN, WALNUTS])
        self.safe = make_recipe(name_cs='Kuře na paprice', meal_types=['dinner'],
                                dish_role='main', dish_family='b', ingredients=[CHICKEN])

    def test_dinner_for_four_with_a_nut_allergy(self):
        plan = build_plan(reading(people=4, allergies={'nuts'}))
        self.assertEqual(ids(plan.meals[0], 'main'), [self.safe.id])
        self.assertIn('Hlídáme: ořechy. Přesto zkontroluj složení.', plan.notes)

    def test_nothing_safe_left_says_so_and_relaxes_nothing(self):
        self.safe.delete()
        plan = build_plan(reading(people=4, allergies={'nuts'}))
        self.assertEqual(plan.meals[0]['dishes'], [])
        self.assertIn('Na 1 jídlo jsme nenašli recept bez: ořechy. Radši nenavrhneme nic.',
                      plan.notes)


class BarbecueTest(TestCase):
    def setUp(self):
        for i, name in enumerate(['Grilované kuře s citronem', 'Grilovaná vepřová panenka',
                                  'Lososové špízy']):
            make_recipe(name_cs=name, meal_types=['lunch', 'dinner'], dish_role='main',
                        dish_family=f'g{i}', ingredients=[CHICKEN if i != 1 else PORK])
        self.veg_grill = make_recipe(name_cs='Květákový steak', meal_types=['lunch', 'dinner'],
                                     dish_role='main', dish_family='kvetak',
                                     ingredients=[CAULI], dietary_tags=VEG)
        make_recipe(name_cs='Zeleninové rizoto', meal_types=['dinner'], dish_role='main',
                    dish_family='rizoto', ingredients=[CAULI], dietary_tags=VEG)
        for i, name in enumerate(['Rajčatový salát', 'Okurkový salát s koprem', 'Fazolový salát']):
            make_recipe(name_cs=name, meal_types=['lunch', 'dinner'], dish_role='side',
                        dish_family=f's{i}', ingredients=[TOMATO], dietary_tags=VEG)
        make_recipe(name_cs='Kuře na paprice', meal_types=['dinner'], dish_role='main',
                    dish_family='paprika', ingredients=[CHICKEN])

    def bbq(self, **kw):
        base = dict(kind='table', table_style='grill', label='Grilovačka', people=6,
                    diets=[DietNeed('vegetarian', 1)], meals={'dinner': 1})
        base.update(kw)
        return build_plan(reading(**base))

    def test_barbecue_for_six_with_one_vegetarian(self):
        plan = self.bbq()
        self.assertEqual(len(plan.meals), 1)
        meal = plan.meals[0]
        mains = [d for d in meal['dishes'] if d['role'] == 'main']
        self.assertEqual(len(mains), 2)
        self.assertEqual(sorted(d['people'] for d in mains), [2, 3])  # 5 portions shared
        self.assertTrue(all('vegetarian' not in d['dietary_tags'] for d in mains))
        self.assertTrue(all('gril' in d['name'].lower() or 'špíz' in d['name'].lower()
                            for d in mains), mains)
        veg = dish(meal, 'diet_main')
        self.assertEqual((veg['recipe_id'], veg['people']), (self.veg_grill.id, 1))
        sides = [d for d in meal['dishes'] if d['role'] == 'side']
        self.assertEqual(len(sides), 2)
        self.assertTrue(all(d['people'] == 6 for d in sides))
        self.assertTrue(all('vegetarian' in d['dietary_tags'] for d in sides))  # everyone eats them
        self.assertEqual(meal['label'], 'Grilovačka')

    def test_a_sauce_or_rice_side_is_not_a_barbecue_side(self):
        from diet_planner.models import CuratedRecipe
        CuratedRecipe.objects.filter(dish_role='side').delete()
        for name in ('Rajská smetanová omáčka', 'Kokosová rýže'):
            make_recipe(name_cs=name, meal_types=['dinner'], dish_role='side',
                        dish_family=name[:5], ingredients=[TOMATO], dietary_tags=VEG)
        sides = [d for d in self.bbq().meals[0]['dishes'] if d['role'] == 'side']
        self.assertEqual([d['side_key'] for d in sides], ['brambory', 'chleb'])

    def test_kuře_na_paprice_is_not_barbecue_food(self):
        names = [d['name'] for d in self.bbq().meals[0]['dishes']]
        self.assertNotIn('Kuře na paprice', names)

    def test_no_vegetarian_grill_dish_takes_the_nearest_and_says_so(self):
        self.veg_grill.delete()
        meal = self.bbq().meals[0]
        veg = dish(meal, 'diet_main')
        self.assertEqual(veg['name'], 'Zeleninové rizoto')
        self.assertTrue(veg['nearest'])

    def test_everyone_vegetarian_barbecue(self):
        meal = self.bbq(diets=[DietNeed('vegetarian')], people=4).meals[0]
        for d in meal['dishes']:
            self.assertIn('vegetarian', d['dietary_tags'])

    def test_barbecue_with_a_nut_allergy_checks_every_dish(self):
        make_recipe(name_cs='Salát s vlašskými ořechy', meal_types=['dinner'], dish_role='side',
                    dish_family='nut', ingredients=[TOMATO, WALNUTS], dietary_tags=VEG)
        for _ in range(5):  # never picked, whatever the seed
            meal = self.bbq(allergies={'nuts'}).meals[0]
            self.assertNotIn('Salát s vlašskými ořechy', [d['name'] for d in meal['dishes']])


class NotYetTest(TestCase):
    def test_tapas_courses_and_unsupported_wait_for_later_steps(self):
        for kw in (dict(kind='table', table_style='small_plates', dishes=6),
                   dict(kind='courses', courses=['soup', 'main', 'dessert']),
                   dict(kind='unsupported', label='Raclette', unsupported_reason='tabletop')):
            plan = build_plan(reading(**kw))
            self.assertEqual(plan.meals, [])
            self.assertTrue(plan.not_yet)


class MealDishesTest(TestCase):
    def test_an_old_meal_reads_as_one_dish(self):
        old = {'name': 'Guláš', 'curated_recipe_id': 7, 'slot': 'dinner', 'index': 0}
        self.assertEqual(meal_dishes(old), [{'role': 'main', 'recipe_id': 7, 'name': 'Guláš',
                                             'people': None, 'meal': old}])

    def test_a_new_meal_keeps_its_list(self):
        new = {'name': 'Guláš', 'dishes': [{'role': 'main', 'recipe_id': 7}]}
        self.assertEqual(meal_dishes(new), new['dishes'])
