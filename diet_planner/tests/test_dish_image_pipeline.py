"""imageDevelopment pipeline: recipe -> scene -> ingredient refs -> dish photo ->
Slack review loop (approve / feedback with session memory) -> dish webp.

Gemini and Slack are faked; no network."""
import io
import json

import pytest
from PIL import Image

from diet_planner.dish_images import ingredients, pipeline, review, scene
from diet_planner.dish_images.gemini import ImageResult
from diet_planner.dish_images.session import DishSession

RECIPE = {
    'slug': 'segedinsky-gulas',
    'name': 'Segedínský guláš',
    'description': 'Vepřové s kysaným zelím a smetanou.',
    'ingredients': [
        {'name': 'vepřové maso'}, {'name': 'kysané zelí'}, {'name': 'sůl'},
        {'name': 'mletý pepř'}, {'name': 'voda'}, {'name': 'houskový knedlík'},
        {'name': 'hladká mouka'}, 'not-a-dict', {'name': ''},
    ],
}


def png_bytes(color='red'):
    buf = io.BytesIO()
    Image.new('RGB', (40, 30), color).save(buf, 'PNG')
    return buf.getvalue()


class FakeGen:
    def __init__(self):
        self.text_prompts = []
        self.image_calls = []

    def text_json(self, prompt):
        self.text_prompts.append(prompt)
        if 'feedback' in prompt.lower():
            return {'scene': dict(SCENE, light='bright midday daylight'),
                    'edit_instruction': 'Make the light brighter and add more sauce.'}
        return dict(SCENE)

    def image(self, parts, aspect='4:3'):
        self.image_calls.append((parts, aspect))
        return ImageResult(data=png_bytes('blue'), model='fake-pro', usage={'in': 10, 'out': 20})

    def ingredient_image(self, prompt):
        return self.image([prompt], aspect='1:1')


SCENE = {'flat': 'loft', 'tableware': 'grey stoneware plate', 'light': 'overcast daylight',
         'props': ['linen napkin'], 'camera': '45 degrees', 'scene_sentence': 'A loft table.'}


class FakeSlack:
    bot_user_id = 'UBOT'

    def __init__(self):
        self.threads = {}
        self.posted_images = []
        self.said = []
        self._n = 100

    def _ts(self):
        self._n += 1
        return f'{self._n}.000'

    def open_thread(self, text):
        ts = self._ts()
        self.threads[ts] = []
        return ts

    def post_version(self, thread_ts, path, title):
        self.posted_images.append((thread_ts, str(path), title))
        return self._ts()

    def replies(self, thread_ts):
        return self.threads[thread_ts]

    def say(self, thread_ts, text):
        self.said.append((thread_ts, text))

    def human_reply(self, thread_ts, text):
        self.threads[thread_ts].append({'ts': self._ts(), 'user': 'UOWNER', 'text': text})


@pytest.fixture
def env(tmp_path):
    return {'gen': FakeGen(), 'slack': FakeSlack(),
            'workdir': tmp_path / 'work', 'output_dir': tmp_path / 'dishes'}


# --- ingredients -----------------------------------------------------------

def test_visual_ingredients_drop_pantry_basics_and_junk():
    assert ingredients.visual_ingredients(RECIPE) == [
        'vepřové maso', 'kysané zelí', 'houskový knedlík']


def test_visual_ingredients_are_capped():
    many = {'ingredients': [{'name': f'věc {i}'} for i in range(20)]}
    assert len(ingredients.visual_ingredients(many)) == ingredients.MAX_REFS


def test_ingredient_refs_are_cached_in_the_library(tmp_path):
    gen = FakeGen()
    lib = tmp_path / 'lib'
    first = ingredients.ensure_refs(['kysané zelí'], gen=gen, library_dir=lib)
    again = ingredients.ensure_refs(['kysané zelí'], gen=gen, library_dir=lib)
    assert first == again and first[0].exists()
    assert len(gen.image_calls) == 1
    prompt = gen.image_calls[0][0][0]
    assert 'kysané zelí' in prompt and 'white' in prompt


# --- scene -----------------------------------------------------------------

def test_scene_prompt_is_contemporary_and_avoids_used_scenes():
    used = [{'flat': 'loft', 'tableware': 'grey plate', 'light': 'overcast'}]
    p = scene.scene_prompt(RECIPE, used)
    assert 'Segedínský guláš' in p
    assert 'loft' in p and 'DIFFERENT' in p
    assert 'retro' in p.lower()  # explicitly forbidden
    for flat in scene.POOLS['flat']:
        assert 'grandm' not in flat.lower() and 'panelák' not in flat.lower()


def test_dish_prompt_names_ingredients_and_forbids_text():
    p = scene.dish_prompt(RECIPE, SCENE, ['vepřové maso', 'houskový knedlík'])
    assert 'Segedínský guláš' in p and 'grey stoneware plate' in p
    assert 'houskový knedlík' in p
    assert 'No text' in p


# --- review verdicts -------------------------------------------------------

@pytest.mark.parametrize('text', ['ok', 'OK', 'ano', 'schvaluji', 'Beru!', ':white_check_mark:', '✅', '👍'])
def test_approval_words(text):
    msgs = [{'ts': '5.0', 'user': 'U1', 'text': text}]
    assert review.read_verdict(msgs, since_ts='4.0', bot_user_id='UBOT') == ('approve', '')


def test_feedback_joins_new_human_replies_only():
    msgs = [
        {'ts': '3.0', 'user': 'U1', 'text': 'old feedback'},
        {'ts': '5.0', 'user': 'UBOT', 'text': 'bot chatter'},
        {'ts': '6.0', 'user': 'U1', 'text': 'more sauce'},
        {'ts': '7.0', 'bot_id': 'B1', 'text': 'other bot'},
        {'ts': '8.0', 'user': 'U1', 'text': 'brighter please'},
    ]
    assert review.read_verdict(msgs, since_ts='4.0', bot_user_id='UBOT') == (
        'feedback', 'more sauce\nbrighter please')


def test_no_new_replies_means_waiting():
    msgs = [{'ts': '3.0', 'user': 'U1', 'text': 'ok'}]
    assert review.read_verdict(msgs, since_ts='4.0', bot_user_id='UBOT') == (None, '')


# --- pipeline --------------------------------------------------------------

def test_start_generates_v1_with_ingredient_refs_and_posts_it(env):
    s = pipeline.start(RECIPE, **{k: env[k] for k in ('gen', 'slack', 'workdir')})
    assert s.status == 'open' and len(s.versions) == 1
    v1 = s.versions[0]
    assert v1['n'] == 1 and (env['workdir'] / 'segedinsky-gulas' / 'v1.png').exists()
    # dish call = prompt + one image per visual ingredient (variant A)
    dish_parts, aspect = env['gen'].image_calls[-1]
    assert isinstance(dish_parts[0], str) and len(dish_parts) == 1 + 3
    assert aspect == '4:3'
    assert env['slack'].posted_images[0][0] == s.thread_ts
    # memory persisted
    saved = json.loads((env['workdir'] / 'segedinsky-gulas' / 'session_memory.json').read_text())
    assert saved['scene']['tableware'] == SCENE['tableware']
    assert saved['scene']['flat'] in scene.POOLS['flat']      # assigned in code, not by the LLM
    assert saved['versions'][0]['prompt'] == v1['prompt']


def test_start_passes_scenes_of_other_dishes_as_used(env):
    first = pipeline.start(RECIPE, **{k: env[k] for k in ('gen', 'slack', 'workdir')})
    other = dict(RECIPE, slug='kulajda', name='Kulajda')
    second = pipeline.start(other, **{k: env[k] for k in ('gen', 'slack', 'workdir')})
    used_part = env['gen'].text_prompts[-1].split('Already used')[1]
    assert first.scene['flat'] in used_part
    assert second.scene['flat'] != first.scene['flat']


def test_poll_waits_without_replies(env):
    s = pipeline.start(RECIPE, **{k: env[k] for k in ('gen', 'slack', 'workdir')})
    assert pipeline.poll(s, **env) == 'waiting'


def test_feedback_regenerates_from_previous_image_with_full_memory(env):
    s = pipeline.start(RECIPE, **{k: env[k] for k in ('gen', 'slack', 'workdir')})
    env['slack'].human_reply(s.thread_ts, 'too dark, more sauce')
    assert pipeline.poll(s, **env) == 'regenerated'
    env['slack'].human_reply(s.thread_ts, 'now plate is too big')
    assert pipeline.poll(s, **env) == 'regenerated'

    assert [v['n'] for v in s.versions] == [1, 2, 3]
    assert s.versions[0]['feedback'] == 'too dark, more sauce'
    assert s.versions[1]['feedback'] == 'now plate is too big'
    # refine step sees ALL earlier feedback (session memory), not just the latest
    refine_prompt = env['gen'].text_prompts[-1]
    assert 'too dark, more sauce' in refine_prompt and 'now plate is too big' in refine_prompt
    # edit call: instruction text, previous image, then ingredient refs
    parts, _ = env['gen'].image_calls[-1]
    assert 'Make the light brighter' in parts[0]
    assert parts[1] == (env['workdir'] / 'segedinsky-gulas' / 'v2.png').read_bytes()
    assert len(parts) == 2 + 3
    assert s.scene['light'] == 'bright midday daylight'
    # resumable: reload from disk equals in-memory
    assert DishSession.load(env['workdir'], 'segedinsky-gulas').versions == s.versions


def test_approve_exports_latest_version_as_webp(env):
    s = pipeline.start(RECIPE, **{k: env[k] for k in ('gen', 'slack', 'workdir')})
    env['slack'].human_reply(s.thread_ts, 'ok')
    assert pipeline.poll(s, **env) == 'approved'
    out = env['output_dir'] / 'segedinsky-gulas.webp'
    assert out.exists() and Image.open(out).format == 'WEBP'
    assert s.status == 'approved' and s.approved_version == 1
    # approved sessions are left alone afterwards
    env['slack'].human_reply(s.thread_ts, 'more sauce')
    assert pipeline.poll(s, **env) == 'approved'
    assert len(s.versions) == 1


# --- recipe source ---------------------------------------------------------

class _Resp:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class _FakeHttp:
    def __init__(self):
        self.urls = []

    def get(self, url, params=None, timeout=None):
        self.urls.append((url, params))
        if url.endswith('/77/'):
            return _Resp({'status': 'success', 'data': {
                'name': 'Kulajda', 'description': 'Polévka', 'ingredients': [{'name': 'kopr'}]}})
        page = (params or {}).get('page')
        results = [{'id': 1, 'slug': 'other'}] if page == 1 else [{'id': 77, 'slug': 'kulajda'}]
        return _Resp({'status': 'success', 'data': {'results': results, 'has_next': page == 1}})


@pytest.mark.django_db
def test_recipe_falls_back_to_public_api_across_pages():
    from diet_planner.dish_images.recipe_source import load_recipe
    http = _FakeHttp()
    r = load_recipe('kulajda', session=http)
    assert r == {'slug': 'kulajda', 'name': 'Kulajda', 'description': 'Polévka',
                 'ingredients': [{'name': 'kopr'}]}
    assert [p for _, p in http.urls[:2]] == [{'page': 1}, {'page': 2}]


@pytest.mark.django_db
def test_unknown_recipe_raises():
    from diet_planner.dish_images.recipe_source import load_recipe

    class Empty(_FakeHttp):
        def get(self, url, params=None, timeout=None):
            return _Resp({'data': {'results': [], 'has_next': False}})

    with pytest.raises(LookupError):
        load_recipe('nope', session=Empty())


# --- management command ----------------------------------------------------

@pytest.mark.django_db
def test_command_start_then_poll_approve(tmp_path, monkeypatch, settings):
    from django.core.management import call_command

    from diet_planner.management.commands import dish_images as cmd

    settings.DISH_IMAGE_WORKDIR = tmp_path / 'work'
    gen, slack = FakeGen(), FakeSlack()
    monkeypatch.setattr(cmd.Command, '_deps', lambda self: (gen, slack))
    monkeypatch.setattr(cmd, 'load_recipe', lambda slug: dict(RECIPE, slug=slug))
    monkeypatch.setattr(cmd, '_output_dir', lambda: tmp_path / 'dishes')

    call_command('dish_images', 'start', 'segedinsky-gulas')
    call_command('dish_images', 'start', 'segedinsky-gulas')   # existing session is not redone
    assert len(slack.posted_images) == 1

    s = DishSession.load(tmp_path / 'work', 'segedinsky-gulas')
    slack.human_reply(s.thread_ts, 'ok')
    call_command('dish_images', 'poll')
    assert (tmp_path / 'dishes' / 'segedinsky-gulas.webp').exists()
    assert DishSession.load(tmp_path / 'work', 'segedinsky-gulas').status == 'approved'


# --- variety is enforced in code, not left to the LLM ------------------------

def test_assign_picks_least_used_flat_and_light():
    used = [{'flat': f, 'light': scene.POOLS['light'][0]} for f in scene.POOLS['flat'][:-1]]
    picked = scene.assign(used, 'any-slug')
    assert picked['flat'] == scene.POOLS['flat'][-1]
    assert picked['light'] != scene.POOLS['light'][0]


def test_assign_is_stable_per_slug_and_spreads_across_slugs():
    assert scene.assign([], 'kulajda') == scene.assign([], 'kulajda')
    flats = {scene.assign([], f'dish-{i}')['flat'] for i in range(20)}
    assert len(flats) > 3


def test_scene_prompt_fixes_the_assigned_flat_and_light():
    fixed = {'flat': 'dark modern kitchen', 'light': 'evening pendant'}
    p = scene.scene_prompt(RECIPE, [], fixed)
    assert 'dark modern kitchen' in p and 'evening pendant' in p and 'exactly' in p.lower()


def test_scene_prompt_forbids_bread_next_to_a_side():
    # owner feedback 2026-11-30 on segedínský: "bread and dumpling does not go well together"
    p = scene.scene_prompt(RECIPE, [])
    assert 'No bread' in p and 'knedlík' in p
