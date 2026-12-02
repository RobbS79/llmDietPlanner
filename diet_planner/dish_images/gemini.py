"""Thin adapter over the google-genai SDK so the pipeline can be faked in tests.

`google-genai` (not the deprecated `google-generativeai` used elsewhere) is
needed for Nano Banana Pro; it is imported lazily so the rest of the app and
the test suite never depend on it.
"""
import json
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

TEXT_MODEL = 'gemini-2.5-flash'
DISH_MODELS = ('gemini-3-pro-image', 'gemini-3.1-flash-image')   # Nano Banana Pro, then fallback
INGREDIENT_MODELS = ('gemini-3.1-flash-image', 'gemini-2.5-flash-image')


@dataclass
class ImageResult:
    data: bytes
    model: str
    usage: dict = field(default_factory=dict)


class GeminiImages:
    def __init__(self, api_key: str):
        from google import genai
        from google.genai import types

        self._types = types
        self._client = genai.Client(api_key=api_key,
                                    http_options=types.HttpOptions(api_version='v1beta'))

    def text_json(self, prompt: str) -> dict:
        resp = self._client.models.generate_content(
            model=TEXT_MODEL, contents=prompt,
            config=self._types.GenerateContentConfig(
                response_mime_type='application/json', temperature=1.0))
        return json.loads(resp.text)

    def image(self, parts, aspect: str = '4:3', models=DISH_MODELS) -> ImageResult:
        """`parts`: str prompts and raw image bytes (PNG/JPEG), in order."""
        types = self._types
        contents = [
            p if isinstance(p, str) else types.Part.from_bytes(data=p, mime_type=_mime(p))
            for p in parts
        ]
        cfg = types.GenerateContentConfig(
            response_modalities=['IMAGE'],
            image_config=types.ImageConfig(aspect_ratio=aspect, image_size='1K'))
        last_exc = None
        for model in models:
            try:
                resp = self._client.models.generate_content(model=model, contents=contents, config=cfg)
                data = _first_image(resp)
                u = resp.usage_metadata
                usage = {'in': u.prompt_token_count, 'out': u.candidates_token_count} if u else {}
                return ImageResult(data=data, model=model, usage=usage)
            except Exception as exc:  # noqa: BLE001 - fall back to the next model, report at the end
                logger.warning('image model %s failed: %s', model, exc)
                last_exc = exc
        raise RuntimeError(f'all image models failed: {last_exc}')

    def ingredient_image(self, prompt: str) -> ImageResult:
        return self.image([prompt], aspect='1:1', models=INGREDIENT_MODELS)


def _mime(data: bytes) -> str:
    return 'image/png' if data[:8] == b'\x89PNG\r\n\x1a\n' else 'image/jpeg'


def _first_image(resp) -> bytes:
    for part in resp.candidates[0].content.parts:
        if part.inline_data and part.inline_data.data:
            return part.inline_data.data
    raise RuntimeError('model returned no image')
