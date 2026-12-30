"""Run real sentences through the request reader and the live LLM (KAN-2325).

Costs one Gemini call per sentence; no database access. The unit tests use
canned LLM answers, so THIS is what shows whether Gemini really understands.

    python manage.py check_request_reading                 # the basic cases
    python manage.py check_request_reading --set tune      # 20 to improve the prompt on
    python manage.py check_request_reading --set holdout   # 10 for the FINAL check only
    python manage.py check_request_reading "Večeře pro 6 lidí"
"""
import json

from django.core.management.base import BaseCommand, CommandError

from diet_planner.management.commands._reading_sentences import HOLDOUT, TUNE
from diet_planner.services.request_reader import read_request

VEGGIE_ONE = [{'tag': 'vegetarian', 'people': 1}]
CASES = [
    ('Barbecue for 6 people, one of them is vegetarian',
     {'kind': 'table', 'table_style': 'grill', 'people': 6, 'diets': VEGGIE_ONE}),
    ('Grilovačka pro 6 lidí, jeden z nich je vegetarián',
     {'kind': 'table', 'table_style': 'grill', 'people': 6, 'diets': VEGGIE_ONE}),
    ('Dneska griluju a přijde pět lidí',
     {'kind': 'table', 'label': 'Grilovačka', 'people': 6, 'host_included': True}),
    ('Večeře pro 6 lidí', {'meals': {'dinner': 1}, 'people': 6}),
    ('3 večeře pro 6 lidí', {'meals': {'dinner': 3}, 'people': 6}),
    ('Jsem máma, vařím pro děti a manžela, do 30 minut',
     {'meals': {'dinner': 5}, 'people': 4, 'max_time_minutes': 30,
      'guessed': ['meals', 'people']}),
    ('Chodím do posilovny, hodně bílkovin, 4 večeře, bez ryb',
     {'meals': {'dinner': 4}, 'people': 2, 'guessed': ['max_time_minutes', 'people']}),
    ('Oběd pro čtyři, syn má alergii na ořechy',
     {'meals': {'lunch': 1}, 'people': 4, 'allergies': ['nuts']}),
    ('Večeře pro dva, jsem alergický na kiwi',
     {'people': 2, 'unhandled_allergies': ['kiwi']}),
    # Product decision 2026-12-27: three kinds of meal + honest "can't yet".
    ('3 večeře pro 6, jeden vegetarián',
     {'kind': 'normal', 'meals': {'dinner': 3}, 'people': 6, 'diets': VEGGIE_ONE}),
    ('Grilovačka pro 6, jeden vegetarián',
     {'kind': 'table', 'label': 'Grilovačka', 'table_style': 'grill', 'people': 6,
      'diets': VEGGIE_ONE, 'max_time_minutes': None}),
    ('Tapas pro 4',
     {'kind': 'table', 'label': 'Tapas', 'table_style': 'small_plates', 'dishes': 6,
      'people': 4, 'guessed': ['dishes']}),
    ('Nedělní oběd pro rodinu',
     {'kind': 'courses', 'label': 'Nedělní oběd', 'meals': {'lunch': 1}, 'people': 4,
      'courses': ['soup', 'main', 'dessert'], 'guessed': ['courses', 'people']}),
    ('Raclette pro 8',
     {'kind': 'unsupported',
      'unsupported_message': 'Raclette zatím neumíme. Můžeme k němu navrhnout saláty a přílohy.'}),
    # The label is the visitor's own word, so either wording is right.
    ('Vánoční cukroví',
     {'kind': 'unsupported',
      'unsupported_message': ('Cukroví zatím neumíme.', 'Vánoční cukroví zatím neumíme.')}),
]
SETS = {'basic': CASES, 'tune': TUNE, 'holdout': HOLDOUT}


def wrong_keys(got: dict, expected: dict) -> dict:
    """The checked keys whose value is wrong; a tuple means any of its values."""
    def ok(value, want):
        return value in want if isinstance(want, tuple) else value == want
    return {k: got.get(k) for k, want in expected.items() if not ok(got.get(k), want)}


class Command(BaseCommand):
    help = 'Check how the live LLM reads real meal requests.'

    def add_arguments(self, parser):
        parser.add_argument('sentence', nargs='*')
        parser.add_argument('--set', choices=sorted(SETS), default='basic', dest='case_set')

    def handle(self, *args, **options):
        if options['sentence']:
            for sentence in options['sentence']:
                self.stdout.write(sentence)
                self.stdout.write(json.dumps(read_request(sentence).to_dict(), ensure_ascii=False))
            return
        cases = SETS[options['case_set']]
        failed = 0
        for sentence, expected in cases:
            got = read_request(sentence).to_dict()
            wrong = wrong_keys(got, expected)
            ok = got['understood'] and not wrong
            failed += not ok
            self.stdout.write(f"{'OK  ' if ok else 'FAIL'} {sentence}")
            if not ok:
                self.stdout.write(f"     wrong    {wrong}\n     expected {expected}\n     got      {got}")
        self.stdout.write(f"{len(cases) - failed} of {len(cases)} understood")
        if failed:
            raise CommandError(f'{failed} sentence(s) misread')
