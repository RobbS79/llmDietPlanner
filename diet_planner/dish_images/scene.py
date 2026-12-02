"""Where the dish is photographed, and the prompts that put it there.

Owner direction (2026-11-30): every dish looks shot in a DIFFERENT real,
contemporary home of a 25-40 year old — never a studio, never retro/granny.
Edit the pools to change the house look; the prompts stay the same.
"""
import hashlib
import json

POOLS = {
    'flat': [
        'bright new-build apartment, white quartz kitchen island, matte black tap blurred behind',
        'renovated city flat with high ceilings, light oak dining table, big window with plants',
        'minimalist Scandinavian-style kitchen, pale birch table, white walls',
        'modern loft, concrete-look countertop, warm wood shelves blurred behind',
        "young couple's flat, round light-wood table by a window, a monstera plant in the corner",
        'contemporary family kitchen, sage-green cabinets blurred behind, white tabletop',
        'sunny balcony with a modern slim metal table, city rooftops softly blurred',
        'open-plan living kitchen, terrazzo countertop, pendant lights out of focus',
        'dark modern kitchen, walnut table, black cabinets blurred behind',
        'evening dinner at a dark-stained oak table, warm modern pendant lamp, candle',
    ],
    'tableware': [
        'matte speckled stoneware bowl (oatmeal colour)', 'wide shallow bowl in charcoal matte glaze',
        'plain white modern round plate with a slight rim', 'handmade-look ceramic plate in soft sage green',
        'deep pasta bowl in warm terracotta', 'light grey stoneware plate',
        'small modern cast-iron pan', 'pale blue glazed ceramic bowl', 'black matte plate',
    ],
    'light': [
        'bright soft morning daylight from a large window', 'overcast daylight, even and fresh',
        'late-afternoon sun from the side, gentle warm highlights', 'midday daylight bounced off white walls',
        'evening, warm modern pendant light, cosy but crisp',
    ],
    'props': [
        'a linen napkin', 'a glass carafe of water', 'a small bowl of fresh herbs', 'modern matte cutlery',
        'a sliced sourdough loaf on a board', 'a glass of lemonade', 'a small plant pot',
        'a second plate partly in frame', 'a glass of wine',
    ],
}

SCENE_KEYS = ('flat', 'tableware', 'light')


def _least_used(pool: list, used_values: list, slug: str, salt: str) -> str:
    """Least-used option; ties broken by a stable hash of the slug so a dish
    keeps its flat on a restart and different dishes spread over the pool."""
    counts = {opt: used_values.count(opt) for opt in pool}
    low = min(counts.values())
    candidates = [opt for opt in pool if counts[opt] == low]
    h = int(hashlib.sha1(f'{salt}:{slug}'.encode()).hexdigest(), 16)
    return candidates[h % len(candidates)]


def assign(used: list, slug: str) -> dict:
    """Pick flat and light in code — left to the LLM, every dish drifted to the
    same bright light-oak flat (2026-11-30 run)."""
    return {
        'flat': _least_used(POOLS['flat'], [u.get('flat') for u in used], slug, 'flat'),
        'light': _least_used(POOLS['light'], [u.get('light') for u in used], slug, 'light'),
    }


def scene_prompt(recipe: dict, used: list, fixed: dict = None) -> str:
    fixed_line = (
        f'Use exactly this flat: "{fixed["flat"]}" and exactly this light: "{fixed["light"]}". '
        'Choose the tableware and props to suit the dish and this flat.\n' if fixed else ''
    )
    return (
        'You are a food photo art director for a modern Czech cooking app used by people aged 25-40. '
        'Each dish must look photographed in a DIFFERENT real, contemporary home (2020s interior), '
        'not a studio, lightly lived-in. Nothing retro, rustic, old-fashioned or grandmotherly.\n'
        f'Dish: {recipe["name"]}. Description: {(recipe.get("description") or "")[:200]}\n'
        'Choose from these options (you may adapt details); they must suit the dish '
        '(soup -> bowl, stew with dumplings -> plate, etc.):\n'
        f'{json.dumps(POOLS, ensure_ascii=False, indent=1)}\n'
        'Already used for other dishes — pick a DIFFERENT flat, tableware AND light than these: '
        f'{json.dumps(used, ensure_ascii=False) if used else "none"}.\n'
        f'{fixed_line}'
        'Props must have no printed text or labels. No bread or sourdough as a prop when the dish already '
        'comes with a side (knedlík, brambory, rýže, těstoviny, halušky) — that is not how Czechs eat it.\n'
        'Return JSON: {"flat": str, "tableware": str, "light": str, "props": [max 2 str], '
        '"camera": str, "scene_sentence": one vivid English sentence describing the whole setup}'
    )


def dish_prompt(recipe: dict, scene: dict, ingredient_names: list) -> str:
    return (
        f'A real, unstaged-looking home photo of the finished Czech dish "{recipe["name"]}", '
        f'freshly served and ready to eat. Setting: {scene.get("scene_sentence", "")} '
        f'Served in/on: {scene.get("tableware", "")}. Light: {scene.get("light", "")}. '
        f'Camera: {scene.get("camera", "")}. '
        f'Small background props, out of focus: {", ".join(scene.get("props") or [])}. '
        'Shot on a good phone by a home cook, natural colours, gentle depth of field, '
        'not a glossy studio shot. Contemporary 2020s interior — nothing retro or old-fashioned. '
        'The food itself must be authentic to how this dish is really cooked in Czech homes. '
        'No text anywhere (no newspapers, labels, packaging), no watermark, no people or hands, '
        'no extra ingredients that are not in the recipe. '
        f'The attached photos are the raw ingredients used ({", ".join(ingredient_names)}). '
        'Cook and plate them into this dish: keep their real colours and textures recognisable, '
        'but transformed by cooking (sliced, simmered, browned) — never show them raw or whole.'
    )


def refine_prompt(recipe: dict, scene: dict, versions: list, new_feedback: str) -> str:
    history = [
        {'version': v['n'], 'prompt': v['prompt'], 'owner_feedback': v.get('feedback') or ''}
        for v in versions
    ]
    return (
        'You refine a food photo for a modern Czech cooking app. The owner reviews each version '
        'and writes feedback (often in Czech). Below is the full session memory: every version, the '
        'prompt that made it, and the owner\'s feedback on it. Earlier feedback still applies unless '
        'the owner reversed it.\n'
        f'Dish: {recipe["name"]}\n'
        f'Current scene: {json.dumps(scene, ensure_ascii=False)}\n'
        f'History: {json.dumps(history, ensure_ascii=False, indent=1)}\n'
        f'New feedback on the latest version: {new_feedback}\n'
        'Keep the setting contemporary (nothing retro), no text in the image.\n'
        'Return JSON: {"scene": the updated scene object with the same keys, '
        '"edit_instruction": one or two English sentences telling the image model exactly what to '
        'change in the latest photo and what to keep}'
    )


def edit_prompt(recipe: dict, scene: dict, instruction: str, ingredient_names: list) -> str:
    return (
        f'Edit the FIRST attached image (the latest version of a photo of "{recipe["name"]}"). '
        f'Change: {instruction} Keep everything else as it is. '
        f'Target scene: {scene.get("scene_sentence", "")} '
        f'The remaining attached images are the raw ingredients ({", ".join(ingredient_names)}) '
        'for reference only. No text anywhere, no people or hands, contemporary interior.'
    )
