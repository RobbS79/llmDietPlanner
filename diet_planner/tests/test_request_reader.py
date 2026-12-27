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
                 kind='table', label='Barbecue', table_style='grill', people=6,
                 people_are_guests=False, diets=[{'tag': 'vegetarian', 'people': 1}])
        self.assertEqual((r.kind, r.table_style, r.people, r.meals), ('table', 'grill', 6, {'dinner': 1}))
        self.assertEqual([(d.tag, d.people) for d in r.diets], [('vegetarian', 1)])
        self.assertIsNone(r.max_time_minutes)
        self.assertEqual(r.guessed, set())

    def test_guests_do_not_include_the_host(self):
        r = read('Dneska griluju a přijde pět lidí',
                 kind='table', label='Grilovačka', table_style='grill', people=5,
                 people_are_guests=True)
        self.assertEqual(r.people, 6)
        self.assertTrue(r.host_included)

    def test_an_occasion_is_one_meal_even_if_the_model_counts_people(self):
        r = read('Griluju pro 6', kind='table', table_style='grill', people=6, meals={'lunch': 6})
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
        self.assertEqual((r.meals, r.people), ({'dinner': 14}, 20))

    def test_more_than_twenty_people_is_said_not_cut_silently(self):
        r = read('Oslava pro 30 lidí', kind='table', people=30)
        self.assertEqual((r.people, r.people_asked), (20, 30))
        self.assertEqual(r.to_dict()['people_note'], 'Umíme to nejvýš pro 20 lidí, počítáme tedy s 20.')

    def test_twenty_people_has_no_note(self):
        self.assertIsNone(read('Večeře pro 20', people=20).to_dict()['people_note'])

    def test_twenty_guests_plus_the_host_is_over_the_limit(self):
        r = read('přijde 20 lidí', kind='table', people=20, people_are_guests=True)
        self.assertEqual((r.people, r.people_asked), (20, 21))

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

    def test_llm_failure_flags_unclear_even_when_some_allergens_matched(self):
        # Review of aba319d: kiwi / soy were silently lost when the LLM failed.
        def boom(system, user):
            raise TimeoutError
        r = read_request('mám alergii na ořechy a kiwi', generate=boom)
        self.assertEqual((r.allergies, r.unhandled_allergies), ({'nuts'}, {'unclear'}))
        r = read_request('alergie na sóju a sezam', generate=boom)
        self.assertEqual((r.allergies, r.unhandled_allergies), ({'soy', 'sesame'}, {'unclear'}))

    def test_unusable_llm_answer_counts_as_a_failure(self):
        r = read_request('mám alergii na ořechy a kiwi', generate=lambda s, u: 'no idea')
        self.assertIn('unclear', r.unhandled_allergies)

    def test_soy_in_any_case_form(self):
        for word in ('sóju', 'soju', 'sójou'):
            r = read(f'alergie na {word}', allergies=[word])
            self.assertEqual((r.allergies, r.unhandled_allergies), ({'soy'}, set()), word)

    def test_must_not_is_an_allergy_warning(self):
        # The LLM missed it: the backstop still catches it.
        r = read('Večeře pro 3, dcera nesmí ořechy', people=3, allergies=[])
        self.assertEqual(r.allergies, {'nuts'})
        r = read('dcera nesmi orechy', allergies=[])
        self.assertEqual(r.allergies, {'nuts'})

    def test_cannot_have_milk_is_reported_as_unhandled(self):
        r = read('Obědy pro 2, syn nemůže mléko', allergies=['mléko'])
        self.assertEqual((r.allergies, r.unhandled_allergies), (set(), {'mléko'}))
        r = read('Obědy pro 2, syn nemůže mléko', allergies=[])
        self.assertEqual(r.unhandled_allergies, {'unclear'})

    def test_reading_carries_the_allergy_lines_for_the_screen(self):
        r = read('Večeře, mám alergii na ořechy a kiwi', allergies=['ořechy', 'kiwi'])
        self.assertEqual(r.to_dict()['allergy_notes'], [
            'Hlídáme: ořechy. Přesto zkontroluj složení.',
            'Alergii na kiwi neumíme ohlídat. Zkontroluj prosím suroviny u každého receptu.'])

    def test_plain_dislikes_stay_out(self):
        for text in ('4 večeře, bez ryb', 'Večeře, žádné houby', 'Rychlé večeře, děti nejedí zeleninu'):
            r = read(text, allergies=[])
            self.assertEqual((r.allergies, r.unhandled_allergies), (set(), set()), text)

    def test_allergy_without_diacritics_is_still_recognised(self):
        r = read('vecere pro 4, syn ma alergii na orechy', people=4, allergies=['orechy'])
        self.assertEqual((r.allergies, r.unhandled_allergies), ({'nuts'}, set()))

    def test_backstop_without_diacritics_when_the_llm_misses_it(self):
        r = read('vecere pro 2, mam alergii na arasidy', people=2)
        self.assertEqual(r.allergies, {'peanut'})

    def test_minutes_are_not_nuts(self):
        r = read('Večeře pro dva, mám alergii na kiwi, do 30 minut', people=2, allergies=['kiwi'])
        self.assertEqual((r.allergies, r.unhandled_allergies), (set(), {'kiwi'}))

    def test_gluten_inside_a_word_still_counts(self):
        self.assertEqual(read('Mám alergii, jím jen bezlepkové', people=1).allergies, {'gluten'})

    def test_disliking_fish_is_not_an_allergy(self):
        self.assertEqual(read('4 večeře, bez ryb', meals={'dinner': 4}).allergies, set())


class MealKindTest(SimpleTestCase):
    """The three kinds of meal (product decision 2026-12-27), never asked."""

    def test_normal_meals_by_default(self):
        r = read('3 večeře pro 6 lidí', meals={'dinner': 3}, people=6)
        self.assertEqual((r.kind, r.label, r.dishes, r.courses), ('normal', None, None, []))
        self.assertFalse(r.host_included)

    def test_unknown_kind_is_normal(self):
        self.assertEqual(read('Večeře pro 2', kind='banquet', people=2).kind, 'normal')

    def test_tapas_is_a_shared_table_of_six_small_dishes_by_guess(self):
        r = read('Tapas pro 4', kind='table', label='Tapas', table_style='small_plates', people=4)
        self.assertEqual((r.kind, r.label, r.table_style), ('table', 'Tapas', 'small_plates'))
        self.assertEqual((r.dishes, r.meals, r.people), (6, {'dinner': 1}, 4))
        self.assertIn('dishes', r.guessed)
        self.assertIsNone(r.max_time_minutes)  # nobody times a shared table
        self.assertNotIn('max_time_minutes', r.guessed)

    def test_stated_number_of_dishes_wins(self):
        r = read('Tapas pro 4, 8 druhů', kind='table', label='Tapas',
                 table_style='small_plates', people=4, dishes=8)
        self.assertEqual(r.dishes, 8)
        self.assertNotIn('dishes', r.guessed)

    def test_barbecue_leaves_the_dish_count_to_the_plan(self):
        r = read('Grilovačka pro 6', kind='table', label='Grilovačka', table_style='grill', people=6)
        self.assertIsNone(r.dishes)
        self.assertNotIn('dishes', r.guessed)

    def test_sunday_lunch_guesses_soup_main_and_dessert(self):
        r = read('Nedělní oběd pro rodinu', kind='courses', label='Nedělní oběd', family=True,
                 meal_kinds=['lunch'])
        self.assertEqual((r.kind, r.label, r.meals), ('courses', 'Nedělní oběd', {'lunch': 1}))
        self.assertEqual(r.courses, ['soup', 'main', 'dessert'])
        self.assertEqual(r.people, 4)
        self.assertEqual(r.guessed, {'courses', 'people'})
        self.assertIsNone(r.max_time_minutes)

    def test_named_courses_are_kept_in_serving_order(self):
        r = read('Oběd: hlavní jídlo a polévka', kind='courses', label='Oběd',
                 courses=['main', 'soup', 'main', 'cocktail'], meal_kinds=['lunch'])
        self.assertEqual(r.courses, ['soup', 'main'])
        self.assertNotIn('courses', r.guessed)

    def test_raclette_is_honestly_not_supported(self):
        r = read('Raclette pro 8', kind='unsupported', label='Raclette',
                 unsupported_reason='tabletop', people=8)
        self.assertEqual((r.kind, r.meals, r.guessed), ('unsupported', {}, set()))
        self.assertEqual(r.unsupported_message(),
                         'Raclette zatím neumíme. Můžeme k němu navrhnout saláty a přílohy.')

    def test_christmas_cookies_are_honestly_not_supported(self):
        r = read('Vánoční cukroví', kind='unsupported', label='Cukroví', unsupported_reason='baking')
        self.assertEqual(r.unsupported_message(), 'Cukroví zatím neumíme.')

    def test_unsupported_without_label_still_says_so(self):
        r = read('Fondue', kind='unsupported')
        self.assertEqual(r.unsupported_message(), 'Tohle zatím neumíme.')

    def test_supported_requests_have_no_message(self):
        self.assertIsNone(read('3 večeře', meals={'dinner': 3}).unsupported_message())

    def test_label_is_trimmed_and_capitalised(self):
        r = read('tapas', kind='table', label='  tapas večer ', table_style='small_plates')
        self.assertEqual(r.label, 'Tapas večer')

    def test_to_dict_carries_the_unsupported_reason(self):
        r = read('Raclette pro 8', kind='unsupported', label='Raclette',
                 unsupported_reason='tabletop', people=8)
        self.assertEqual(r.to_dict()['unsupported_reason'], 'tabletop')

    def test_to_dict_carries_the_new_fields(self):
        d = read('Tapas pro 4', kind='table', label='Tapas', table_style='small_plates',
                 people=3, people_are_guests=True).to_dict()
        self.assertEqual({k: d[k] for k in ('kind', 'label', 'table_style', 'dishes', 'courses',
                                            'host_included', 'unsupported_message')},
                         {'kind': 'table', 'label': 'Tapas', 'table_style': 'small_plates', 'dishes': 6,
                          'courses': [], 'host_included': True, 'unsupported_message': None})


class CurrentPlanFlowTest(SimpleTestCase):
    def test_one_vegetarian_still_restricts_the_whole_plan(self):
        """Documents today's behaviour, NOT the goal: the plan builder applies the
        diet to everyone. Flip this when the plan is built from RequestReading."""
        goal = SimpleNamespace(prompt='Grilovačka pro 6 lidí, jeden z nich je vegetarián',
                               dietary_restrictions='')
        self.assertIn('vegetarian', RestrictionResolver().resolve(goal).tags)


class ReadingGateTest(SimpleTestCase):
    """The live check's own rules (manage.py check_request_reading)."""

    def test_wrong_keys_lists_only_mismatches(self):
        from diet_planner.management.commands.check_request_reading import wrong_keys
        got = {'people': 6, 'kind': 'table'}
        self.assertEqual(wrong_keys(got, {'people': 6, 'kind': 'normal'}), {'kind': 'table'})

    def test_a_tuple_allows_any_of_its_values(self):
        from diet_planner.management.commands.check_request_reading import wrong_keys
        allowed = {'unsupported_message': ('Cukroví zatím neumíme.', 'Vánoční cukroví zatím neumíme.')}
        self.assertEqual(wrong_keys({'unsupported_message': 'Vánoční cukroví zatím neumíme.'}, allowed), {})
        self.assertEqual(wrong_keys({'unsupported_message': 'Jiné.'}, allowed), {'unsupported_message': 'Jiné.'})

    def test_the_gate_has_twenty_one_tune_and_ten_holdout_sentences(self):
        from diet_planner.management.commands._reading_sentences import HOLDOUT, TUNE
        self.assertEqual((len(TUNE), len(HOLDOUT)), (21, 10))
        self.assertIn('dcera nesmí ořechy', ' '.join(s for s, _ in TUNE))
        self.assertFalse({s for s, _ in TUNE} & {s for s, _ in HOLDOUT})

    def test_holdout_unsupported_dishes_are_not_named_in_the_prompt(self):
        # Otherwise the final check only tests that the model can copy.
        import re
        from diet_planner.management.commands._reading_sentences import HOLDOUT
        from diet_planner.services.request_reader import _SYSTEM_PROMPT
        prompt = _SYSTEM_PROMPT.lower()
        for sentence, expected in HOLDOUT:
            if expected.get('kind') != 'unsupported':
                continue
            for word in re.findall(r'\w{5,}', sentence.lower()):
                self.assertNotIn(word, prompt, sentence)
