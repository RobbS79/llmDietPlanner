"""The planner's Gemini call sites use the fallback model on overload."""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings
from google.api_core import exceptions as gexc


class FakeModelFactory:
    """Stands in for genai.GenerativeModel: the primary model is overloaded."""

    def __init__(self, reply_text):
        self.created = []
        self.reply_text = reply_text

    def __call__(self, model_name, system_instruction=None, **_kwargs):
        factory = self
        factory.created.append(model_name)

        class _Model:
            def generate_content(self, *args, **kwargs):
                if model_name == 'primary-model':
                    raise gexc.ServiceUnavailable('This model is currently experiencing high demand')
                return SimpleNamespace(
                    text=factory.reply_text,
                    candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name='STOP'))],
                    usage_metadata=SimpleNamespace(prompt_token_count=1, candidates_token_count=1,
                                                   total_token_count=2),
                )

        return _Model()


@override_settings(GEMINI_MODEL='primary-model', GEMINI_FALLBACK_MODEL='fallback-model',
                   GEMINI_API_KEY='test-key')
class FallbackWiringTests(SimpleTestCase):

    def test_prompt_facet_extraction_falls_back_on_overload(self):
        from diet_planner.services import prompt_facets

        factory = FakeModelFactory(reply_text='{"cuisines": []}')
        with mock.patch('google.generativeai.GenerativeModel', factory), \
                mock.patch('google.generativeai.configure'):
            text = prompt_facets._default_generate('system', 'user text')

        self.assertEqual(text, '{"cuisines": []}')
        self.assertEqual(factory.created, ['primary-model', 'fallback-model'])

    def test_slot_meal_call_falls_back_on_overload(self):
        from diet_planner.llm_service import GeminiService

        factory = FakeModelFactory(reply_text='{"meal": {"name": "Test"}}')
        with mock.patch('google.generativeai.GenerativeModel', factory), \
                mock.patch('google.generativeai.configure'), \
                mock.patch.object(GeminiService, '_unwrap_single_meal',
                                  return_value={'name': 'Test'}):
            service = GeminiService()
            service.default_model = 'primary-model'
            out = service._single_meal_call(system_prompt='system', brief='brief',
                                            model='primary-model', slot='lunch')

        self.assertEqual(out['meal'], {'name': 'Test'})
        self.assertEqual(factory.created, ['primary-model', 'fallback-model'])
