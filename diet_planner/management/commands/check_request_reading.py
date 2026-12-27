"""Run real sentences through the request reader and the live LLM (KAN-2325).

Costs one Gemini call per sentence; no database access. The unit tests use
canned LLM answers, so THIS is what shows whether Gemini really understands.

    python manage.py check_request_reading
    python manage.py check_request_reading "Večeře pro 6 lidí"
"""
import json

from django.core.management.base import BaseCommand, CommandError

from diet_planner.services.request_reader import read_request

VEGGIE_ONE = [{'tag': 'vegetarian', 'people': 1}]
CASES = [
    ('Barbecue for 6 people, one of them is vegetarian',
     {'occasion': 'barbecue', 'people': 6, 'diets': VEGGIE_ONE}),
    ('Grilovačka pro 6 lidí, jeden z nich je vegetarián',
     {'occasion': 'barbecue', 'people': 6, 'diets': VEGGIE_ONE}),
    ('Dneska griluju a přijde pět lidí', {'occasion': 'barbecue', 'people': 6}),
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
]


class Command(BaseCommand):
    help = 'Check how the live LLM reads real meal requests.'

    def add_arguments(self, parser):
        parser.add_argument('sentence', nargs='*')

    def handle(self, *args, **options):
        if options['sentence']:
            for sentence in options['sentence']:
                self.stdout.write(sentence)
                self.stdout.write(json.dumps(read_request(sentence).to_dict(), ensure_ascii=False))
            return
        failed = 0
        for sentence, expected in CASES:
            got = read_request(sentence).to_dict()
            wrong = {k: got[k] for k, v in expected.items() if got[k] != v}
            ok = got['understood'] and not wrong
            failed += not ok
            self.stdout.write(f"{'OK  ' if ok else 'FAIL'} {sentence}")
            if not ok:
                self.stdout.write(f"     expected {expected}\n     got      {got}")
        self.stdout.write(f"{len(CASES) - failed} of {len(CASES)} understood")
        if failed:
            raise CommandError(f'{failed} sentence(s) misread')
