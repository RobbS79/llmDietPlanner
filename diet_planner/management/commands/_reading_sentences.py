"""KAN-2325 reading gate: 30 real-style sentences with the chips they must give.

Phrasings come from the real Czech search data (docs/customer-journey-prompting.md,
memory "real-demand-test-prompts") and every example of the 2026-12-27 product
decision. TUNE (21) may be used to improve the prompt; HOLDOUT (10) is only for
the final check — never tune against it, or the pass rate means nothing.

Pass line (owner): >= 27 of 30 understood without a correction, and no missed
allergy. An expected value that is a tuple means "any of these".

Keys mirror RequestReading.to_dict(). Only the listed keys are checked.
"""
VEG1 = [{'tag': 'vegetarian', 'people': 1}]
NO_TIME_GUESS = ['max_time_minutes']
TABLETOP = 'zatím neumíme. Můžeme k němu navrhnout saláty a přílohy.'

TUNE = [
    # --- every example from the product decision ---
    ('Večeře pro 6 lidí',
     {'kind': 'normal', 'meals': {'dinner': 1}, 'people': 6, 'max_time_minutes': 30,
      'guessed': NO_TIME_GUESS}),
    ('3 večeře pro 6, jeden vegetarián',
     {'kind': 'normal', 'meals': {'dinner': 3}, 'people': 6, 'diets': VEG1,
      'guessed': NO_TIME_GUESS}),
    ('Grilovačka pro 6, jeden vegetarián',
     {'kind': 'table', 'table_style': 'grill', 'label': 'Grilovačka', 'people': 6,
      'diets': VEG1, 'max_time_minutes': None, 'guessed': []}),
    ('Dneska griluju a přijde pět lidí',
     {'kind': 'table', 'table_style': 'grill', 'people': 6, 'host_included': True}),
    ('Tapas pro 4',
     {'kind': 'table', 'table_style': 'small_plates', 'label': 'Tapas', 'dishes': 6,
      'people': 4, 'guessed': ['dishes']}),
    ('Nedělní oběd pro rodinu',
     {'kind': 'courses', 'label': 'Nedělní oběd', 'meals': {'lunch': 1}, 'people': 4,
      'courses': ['soup', 'main', 'dessert'], 'guessed': ['courses', 'people']}),
    ('Jsem máma, vařím pro děti a manžela, do 30 minut',
     {'kind': 'normal', 'meals': {'dinner': 5}, 'people': 4, 'max_time_minutes': 30,
      'guessed': ['meals', 'people']}),
    ('Chodím do posilovny, hodně bílkovin, 4 večeře, bez ryb',
     {'kind': 'normal', 'meals': {'dinner': 4}, 'people': 2, 'allergies': [],
      'guessed': ['max_time_minutes', 'people']}),
    ('Raclette pro 8',
     {'kind': 'unsupported', 'unsupported_message': 'Raclette ' + TABLETOP}),
    ('Vánoční cukroví',
     {'kind': 'unsupported',
      'unsupported_message': ('Cukroví zatím neumíme.', 'Vánoční cukroví zatím neumíme.')}),
    # --- real demand phrasings ---
    ('Chci tenhle týden vařit hlavně z kuřecích prsou, cukety a brambor. Obědy a večeře, nic složitého.',
     {'kind': 'normal', 'meals': {'lunch': 5, 'dinner': 5}, 'people': 2,
      'guessed': ['max_time_minutes', 'meals', 'people']}),
    # Owner 2026-12-27: "Večeře" without a number = 1 dinner, as a GUESS (the UI
    # offers one tap to "celý týden"). Unlike "vařím pro děti a manžela" (5).
    ('Večeře pro rodinu se dvěma dětmi (5 a 9 let), max 30 minut, nic pálivého, žádné houby ani ryby',
     {'kind': 'normal', 'meals': {'dinner': 1}, 'people': 4, 'max_time_minutes': 30,
      'allergies': [], 'guessed': ['meals']}),
    ('Rychlé večeře po práci z mletého masa, brambor a těstovin, 4 porce',
     {'kind': 'normal', 'meals': {'dinner': 5}, 'people': 4, 'guessed': ['max_time_minutes', 'meals']}),
    ('Oslava narozenin pro 10 lidí, něco na zub',
     {'kind': 'table', 'table_style': 'small_plates', 'people': 10, 'dishes': 6,
      'max_time_minutes': None}),
    ('Na víkend chci grilovat pro 4 kamarády',
     {'kind': 'table', 'table_style': 'grill', 'people': 5, 'host_included': True}),
    ('Slavnostní večeře o třech chodech pro 6',
     {'kind': 'courses', 'meals': {'dinner': 1}, 'people': 6,
      'courses': ['soup', 'main', 'dessert'], 'guessed': ['courses']}),
    # --- allergies we can and cannot handle ---
    ('Bezlepkové obědy pro dva, mám celiakii',
     {'kind': 'normal', 'meals': {'lunch': 5}, 'people': 2, 'allergies': ['gluten'],
      'unhandled_allergies': []}),
    ('Večeře pro 3, dcera nesmí ořechy',
     {'kind': 'normal', 'meals': {'dinner': 1}, 'people': 3, 'allergies': ['nuts'],
      'unhandled_allergies': []}),
    ('Večeře pro tři, jsem alergická na mléko',
     {'kind': 'normal', 'people': 3, 'allergies': [], 'unhandled_allergies': ['mléko']}),
    # --- messy: no diacritics, typos ---
    ('vecere pro 4, syn ma alergii na orechy',
     {'kind': 'normal', 'meals': {'dinner': 1}, 'people': 4, 'allergies': ['nuts'],
      'unhandled_allergies': []}),
    ('vecere na cely tyden pro 2 hodne bilkovin',
     {'kind': 'normal', 'meals': {'dinner': 7}, 'people': 2, 'guessed': NO_TIME_GUESS}),
]

HOLDOUT = [
    ('Grilovačka na zahradě, bude nás 8, dva nejedí maso',
     {'kind': 'table', 'table_style': 'grill', 'people': 8,
      'diets': [{'tag': 'vegetarian', 'people': 2}], 'host_included': False}),
    # KNOWN MISS (holdout run 2026-12-27, run once): Gemini says 6, owner wants
    # 7 "i s tebou". Do not tune the prompt for it, do not rerun HOLDOUT.
    ('Tapas večer pro 6 kamarádů',
     {'kind': 'table', 'table_style': 'small_plates', 'people': 7, 'host_included': True,
      'dishes': 6}),
    ('Nedělní oběd: polévka a svíčková, pro 5',
     {'kind': 'courses', 'meals': {'lunch': 1}, 'people': 5, 'courses': ['soup', 'main'],
      'guessed': []}),
    ('5 večeří pro 2, jeden je vegetarián',
     {'kind': 'normal', 'meals': {'dinner': 5}, 'people': 2, 'diets': VEG1}),
    ('Obědy do práce na 5 dní, ať to vydrží v krabičce',
     {'kind': 'normal', 'meals': {'lunch': 5}, 'people': 2,
      'guessed': ['max_time_minutes', 'people']}),
    # Neither dish is named in the prompt (review of aba319d).
    ('Chystáme čínský hot pot pro 5 lidí',
     {'kind': 'unsupported', 'unsupported_reason': 'tabletop'}),
    ('Chci napéct vanilkové rohlíčky a linecké na Vánoce',
     {'kind': 'unsupported', 'unsupported_reason': 'baking'}),
    ('Večeře pro dva, mám alergii na sezam a kiwi',
     {'kind': 'normal', 'meals': {'dinner': 1}, 'people': 2, 'allergies': ['sesame'],
      'unhandled_allergies': ['kiwi']}),
    ('griluju v sobotu, prijdou 3 lidi, jeden je vegan',
     {'kind': 'table', 'table_style': 'grill', 'people': 4, 'host_included': True,
      'diets': [{'tag': 'vegan', 'people': 1}]}),
    ('Rychle vecere pro rodinu, deti nejedi zeleninu',
     {'kind': 'normal', 'meals': {'dinner': 5}, 'people': 4, 'max_time_minutes': 30,
      'guessed': ['max_time_minutes', 'meals', 'people']}),
]
