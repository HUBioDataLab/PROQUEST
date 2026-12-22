"""Run from backend with python -m unittest test_model_catalog."""
import unittest
from unittest.mock import patch, Mock

from fastapi import HTTPException
import main
from configModels import get_provider_for_model_name
from model_errors import MODEL_MESSAGE


class ModelTests(unittest.TestCase):
    def test_removed_model_rejected_before_build(self):
        self.assertIsNone(get_provider_for_model_name("gpt-5-mini"))
        with self.assertRaises(HTTPException) as err:
            main.build_llm("gpt-5-mini", main.STORED_KEY_SENTINEL, None)
        self.assertEqual(err.exception.detail, MODEL_MESSAGE)

    def test_search_does_not_retry_deprecation(self):
        req = main.LLMRequest(model="gemini-3.5-flash-lite", api_key="test",
                              verbose=False, question="test", limit=1, retry_count=10)
        with patch.object(main, "build_llm"), patch.object(main, "PROTEINSEARCH_PROMPT_VERSION", "v2"), \
             patch.object(main, "generate_solr_query_v2", side_effect=Exception("model_not_found")) as call, \
             self.assertRaises(HTTPException) as err:
            main.llm_query(req, Mock())
        self.assertEqual(err.exception.status_code, 400)
        call.assert_called_once()

    def test_chat_does_not_reduce_context_for_model_errors(self):
        with patch.object(main, "answerWithProteins", side_effect=Exception("Model abc has been deprecated")) as call, \
             self.assertRaises(HTTPException) as err:
            main.safe_answer_with_proteins(None, "test", "", 10)
        self.assertEqual(err.exception.status_code, 400)
        call.assert_called_once()

    def test_chat_still_retries_context_errors(self):
        result = ("ok", [], [])
        with patch.object(main, "answerWithProteins", side_effect=[Exception("context too long"), result]) as call:
            self.assertEqual(main.safe_answer_with_proteins(None, "test", "", 10), result)
            self.assertEqual(call.call_args.args[3], 5)
