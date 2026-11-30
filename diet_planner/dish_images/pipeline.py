"""Orchestration: start a dish session, then poll its Slack thread."""
import logging
from pathlib import Path

from diet_planner.dish_images import ingredients, review, scene
from diet_planner.dish_images.session import DishSession
from diet_planner.food_images import encode_webp

logger = logging.getLogger(__name__)

LIBRARY = 'ingredient_library'


def _library(workdir) -> Path:
    return Path(workdir) / LIBRARY


def _ref_bytes(session: DishSession, gen, workdir) -> list:
    paths = ingredients.ensure_refs(session.ingredients, gen=gen, library_dir=_library(workdir))
    return [p.read_bytes() for p in paths]


def _add_version(session, *, result, prompt, slack, workdir, feedback_note=''):
    n = len(session.versions) + 1
    path = session.dir(workdir) / f'v{n}.png'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(result.data)
    title = f'v{n}' + (f' — {feedback_note}' if feedback_note else '')
    review_ts = slack.post_version(session.thread_ts, path, title)
    session.versions.append({'n': n, 'path': str(path), 'prompt': prompt, 'model': result.model,
                             'usage': result.usage, 'review_ts': review_ts, 'feedback': ''})
    session.save(workdir)


def start(recipe: dict, *, gen, slack, workdir) -> DishSession:
    used = [{k: s.scene.get(k) for k in scene.SCENE_KEYS}
            for s in DishSession.all(workdir) if s.slug != recipe['slug']]
    fixed = scene.assign(used, recipe['slug'])
    chosen = gen.text_json(scene.scene_prompt(recipe, used, fixed))
    chosen.update(fixed)  # the model may paraphrase; keep the exact assignment for future variety counts
    session = DishSession(slug=recipe['slug'], recipe=recipe, scene=chosen,
                          ingredients=ingredients.visual_ingredients(recipe))
    session.thread_ts = slack.open_thread(
        f':camera: *Fotka jídla — {recipe["name"]}*\nScéna: _{chosen.get("scene_sentence", "")}_')
    session.save(workdir)
    prompt = scene.dish_prompt(recipe, chosen, session.ingredients)
    result = gen.image([prompt, *_ref_bytes(session, gen, workdir)], aspect='4:3')
    _add_version(session, result=result, prompt=prompt, slack=slack, workdir=workdir)
    return session


def poll(session: DishSession, *, gen, slack, workdir, output_dir) -> str:
    if session.status == 'approved':
        return 'approved'
    verdict, text = review.read_verdict(slack.replies(session.thread_ts),
                                        since_ts=session.latest['review_ts'],
                                        bot_user_id=slack.bot_user_id)
    if verdict is None:
        return 'waiting'
    if verdict == 'approve':
        return _approve(session, slack=slack, workdir=workdir, output_dir=output_dir)
    return _regenerate(session, text, gen=gen, slack=slack, workdir=workdir)


def _approve(session, *, slack, workdir, output_dir) -> str:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f'{session.slug}.webp'
    size = encode_webp(Path(session.latest['path']).read_bytes(), out)
    session.status, session.approved_version = 'approved', session.latest['n']
    session.save(workdir)
    slack.say(session.thread_ts, f':white_check_mark: v{session.approved_version} schválena → '
                                 f'`{out.name}` ({size // 1024} kB). Na webu bude po nasazení.')
    return 'approved'


def _regenerate(session, feedback: str, *, gen, slack, workdir) -> str:
    # Record the feedback on the version it was about before asking for the next one,
    # so the refine prompt (and a resumed session) sees the full history.
    session.latest['feedback'] = feedback
    session.save(workdir)
    refined = gen.text_json(scene.refine_prompt(session.recipe, session.scene, session.versions, feedback))
    session.scene = refined.get('scene') or session.scene
    instruction = refined.get('edit_instruction') or feedback
    prompt = scene.edit_prompt(session.recipe, session.scene, instruction, session.ingredients)
    previous = Path(session.latest['path']).read_bytes()
    result = gen.image([prompt, previous, *_ref_bytes(session, gen, workdir)], aspect='4:3')
    _add_version(session, result=result, prompt=prompt, slack=slack, workdir=workdir,
                 feedback_note=instruction[:120])
    return 'regenerated'
