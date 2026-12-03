"""Gemini calls fall back to a second model when the first is overloaded.

Production failure (2026-12-01): gemini-3.5-flash answered 503 "high demand"
and every plan timed out, because each call was pinned to one model.
"""
import unittest

from google.api_core import exceptions as gexc

from diet_planner.services.gemini_fallback import generate_with_fallback


class GenerateWithFallbackTests(unittest.TestCase):

    def test_uses_primary_model_when_it_answers(self):
        tried = []

        def call(model):
            tried.append(model)
            return 'ok-from-' + model

        result = generate_with_fallback(call, primary='primary-model', fallback='fallback-model')

        self.assertEqual(result, 'ok-from-primary-model')
        self.assertEqual(tried, ['primary-model'])

    def test_falls_back_when_primary_is_overloaded(self):
        tried = []

        def call(model):
            tried.append(model)
            if model == 'primary-model':
                raise gexc.ServiceUnavailable('This model is currently experiencing high demand')
            return 'ok-from-' + model

        result = generate_with_fallback(call, primary='primary-model', fallback='fallback-model')

        self.assertEqual(result, 'ok-from-fallback-model')
        self.assertEqual(tried, ['primary-model', 'fallback-model'])

    def test_rate_limit_also_falls_back(self):
        def call(model):
            if model == 'primary-model':
                raise gexc.ResourceExhausted('quota')
            return 'ok-from-' + model

        result = generate_with_fallback(call, primary='primary-model', fallback='fallback-model')

        self.assertEqual(result, 'ok-from-fallback-model')

    def test_other_errors_are_not_retried_on_fallback(self):
        tried = []

        def call(model):
            tried.append(model)
            raise ValueError('bad prompt')

        with self.assertRaises(ValueError):
            generate_with_fallback(call, primary='primary-model', fallback='fallback-model')
        self.assertEqual(tried, ['primary-model'])

    def test_no_fallback_configured_reraises_the_overload(self):
        def call(model):
            raise gexc.ServiceUnavailable('high demand')

        with self.assertRaises(gexc.ServiceUnavailable):
            generate_with_fallback(call, primary='primary-model', fallback='')

    def test_fallback_equal_to_primary_is_not_retried(self):
        tried = []

        def call(model):
            tried.append(model)
            raise gexc.ServiceUnavailable('high demand')

        with self.assertRaises(gexc.ServiceUnavailable):
            generate_with_fallback(call, primary='same-model', fallback='same-model')
        self.assertEqual(tried, ['same-model'])

    def test_fallback_failure_is_raised(self):
        def call(model):
            raise gexc.ServiceUnavailable('still high demand on ' + model)

        with self.assertRaises(gexc.ServiceUnavailable):
            generate_with_fallback(call, primary='primary-model', fallback='fallback-model')


if __name__ == '__main__':
    unittest.main()
