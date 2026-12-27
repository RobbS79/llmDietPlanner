"""Request reader (KAN-2325). LLM answers are canned: these tests pin OUR rules.
Whether Gemini gives such answers is checked by `manage.py check_request_reading`."""
import json
from types import SimpleNamespace

from django.test import SimpleTestCase

from diet_planner.services.request_reader import read_request
from diet_planner.services.restrictions import RestrictionResolver


def read(prompt, **answer):
    return read_request(prompt, generate=lambda system, user: json.dumps(answer))


class RequestReaderTest(SimpleTestCase):
    def test_barbecue_with_one_vegetarian(self):
        r = read('Barbecue for 6 people, one of them is vegetarian',
                 occasion='barbecue', people=6, people_are_guests=False,
                 diets=[{'tag': 'vegetarian', 'people': 1}])
        self.assertEqual((r.occasion, r.people, r.meals), ('barbecue', 6, {'dinner': 1}))
        self.assertEqual([(d.tag, d.people) for d in r.diets], [('vegetarian', 1)])
        self.assertIsNone(r.max_time_minutes)
        self.assertEqual(r.guessed, set())

    def test_guests_do_not_include_the_host(self):
        r = read('Dneska griluju a přijde pět lidí',
                 occasion='barbecue', people=5, people_are_guests=True)
        self.assertEqual(r.people, 6)

    def test_an_occasion_is_one_meal_even_if_the_model_counts_people(self):
        r = read('Griluju pro 6', occasion='barbecue', people=6, meals={'lunch': 6})
        self.assertEqual(r.meals, {'lunch': 1})

    def test_meals_and_people_are_separate(self):
        r = read('3 večeře pro 6 lidí', meals={'dinner': 3}, people=6)
        self.assertEqual((r.meals, r.people), ({'dinner': 3}, 6))
        self.assertEqual(r.guessed, {'max_time_minutes'})

    def test_family_defaults_are_marked_as_guesses(self):
        r = read('Jsem máma, vařím pro děti a manžela, do 30 minut',
                 family=True, max_time_minutes=30)
        self.assertEqual((r.meals, r.people, r.max_time_minutes), ({'dinner': 5}, 4, 30))
        self.assertEqual(r.guessed, {'meals', 'people'})

    def test_kind_without_a_number_keeps_the_kind(self):
        r = read('rychlé snídaně', meals=None, meal_kinds=['breakfast'], people=None)
        self.assertEqual(r.meals, {'breakfast': 5})

    def test_diet_for_the_whole_group_means_everyone(self):
        r = read('večeře pro 2 vegany', meals={'dinner': 1}, people=2,
                 diets=[{'tag': 'vegan', 'people': 2}])
        self.assertIsNone(r.diets[0].people)

    def test_repeated_diet_keeps_the_wider_reading(self):
        r = read('x', people=6, diets=[{'tag': 'vegan', 'people': None},
                                       {'tag': 'vegan', 'people': 1}])
        self.assertEqual([(d.tag, d.people) for d in r.diets], [('vegan', None)])

    def test_bad_values_fall_back_to_defaults(self):
        r = read('x', meals={'dinner': -2, 'brunch': 4}, people='mnoho', diets='vegan')
        self.assertEqual((r.meals, r.people, r.diets), ({'dinner': 5}, 2, []))

    def test_huge_values_are_capped(self):
        r = read('x', meals={'dinner': 99}, people=1000)
        self.assertEqual((r.meals, r.people), ({'dinner': 14}, 30))

    def test_prose_around_the_json_is_tolerated(self):
        r = read_request('oběd pro 3', generate=lambda s, u: (
            '```json\n{"meals": {"lunch": 1}, "people": 3}\n```\nHotovo!'))
        self.assertEqual((r.meals, r.people), ({'lunch': 1}, 3))


class AllergyTest(SimpleTestCase):
    def test_allergy_the_llm_missed_is_still_reported(self):
        r = read('Oběd pro 4, syn má alergii na ořechy', meals={'lunch': 1}, people=4)
        self.assertEqual(r.allergies, {'nuts'})

    def test_unknown_allergy_is_reported_as_unhandled(self):
        r = read('Jsem alergický na kiwi', allergies=['kiwi'])
        self.assertEqual((r.allergies, r.unhandled_allergies), (set(), {'kiwi'}))

    def test_known_and_unknown_together(self):
        r = read('alergie na vejce a kiwi', allergies=['vejce', 'kiwi'])
        self.assertEqual((r.allergies, r.unhandled_allergies), ({'egg'}, {'kiwi'}))

    def test_llm_failure_keeps_allergies_and_says_not_understood(self):
        def boom(system, user):
            raise TimeoutError
        r = read_request('Večeře, mám celiakii', generate=boom)
        self.assertFalse(r.understood)
        self.assertEqual(r.allergies, {'gluten'})
        r = read_request('Jsem alergický na kiwi', generate=boom)
        self.assertEqual(r.unhandled_allergies, {'unclear'})

    def test_disliking_fish_is_not_an_allergy(self):
        self.assertEqual(read('4 večeře, bez ryb', meals={'dinner': 4}).allergies, set())


class CurrentPlanFlowTest(SimpleTestCase):
    def test_one_vegetarian_still_restricts_the_whole_plan(self):
        """Documents today's behaviour, NOT the goal: the plan builder applies the
        diet to everyone. Flip this when the plan is built from RequestReading."""
        goal = SimpleNamespace(prompt='Grilovačka pro 6 lidí, jeden z nich je vegetarián',
                               dietary_restrictions='')
        self.assertIn('vegetarian', RestrictionResolver().resolve(goal).tags)
