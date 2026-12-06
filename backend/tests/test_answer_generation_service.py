import unittest
from unittest.mock import MagicMock, patch

from backend.services import answer_generation_service


class AnswerGenerationServiceTests(unittest.TestCase):
    def setUp(self):
        self.question = "How many annual leave days do employees receive?"
        self.context = "Employees receive 23 days of annual leave."

    @patch.dict(
        "os.environ",
        {
            "LLM_MODE": "auto",
            "LLM_LOCAL_ENABLED": "true",
            "OLLAMA_BASE_URL": "http://ollama:11434/v1",
            "OLLAMA_MODEL": "qwen2.5:7b-instruct-q4_K_M",
            "OPENAI_API_KEY": "cloud-key",
            "OPENAI_MODEL": "gpt-4.1-mini",
        },
        clear=True,
    )
    @patch("backend.services.answer_generation_service.OpenAI")
    def test_local_answer_is_preferred(self, openai_class):
        local_response = MagicMock()
        local_response.choices = [MagicMock()]
        local_response.choices[0].message.content = "Employees receive 23 days."

        local_client = MagicMock()
        local_client.chat.completions.create.return_value = local_response
        openai_class.return_value = local_client

        answer = answer_generation_service.generate_answer(
            question=self.question,
            context=self.context,
        )

        self.assertEqual(answer, "Employees receive 23 days.")
        openai_class.assert_called_once_with(
            api_key="ollama",
            base_url="http://ollama:11434/v1",
            timeout=30.0,
        )

    @patch.dict(
        "os.environ",
        {
            "LLM_MODE": "auto",
            "LLM_LOCAL_ENABLED": "false",
            "OPENAI_API_KEY": "cloud-key",
            "OPENAI_MODEL": "gpt-4.1-mini",
        },
        clear=True,
    )
    @patch("backend.services.answer_generation_service.OpenAI")
    def test_cloud_is_used_when_gpu_local_llm_is_disabled(self, openai_class):
        cloud_response = MagicMock()
        cloud_response.choices = [MagicMock()]
        cloud_response.choices[0].message.content = "Employees receive 23 days."

        cloud_client = MagicMock()
        cloud_client.chat.completions.create.return_value = cloud_response
        openai_class.return_value = cloud_client

        answer = answer_generation_service.generate_answer(
            question=self.question,
            context=self.context,
        )

        self.assertEqual(answer, "Employees receive 23 days.")
        openai_class.assert_called_once_with(
            api_key="cloud-key",
            timeout=30.0,
        )

    @patch.dict(
        "os.environ",
        {"LLM_MODE": "cloud", "LLM_CLOUD_FALLBACK": "false"},
        clear=True,
    )
    def test_error_is_clear_when_no_cloud_api_key_is_configured(self):
        with self.assertRaisesRegex(RuntimeError, "OPENAI_API_KEY"):
            answer_generation_service.generate_answer(
                question=self.question,
                context=self.context,
            )

    @patch.dict(
        "os.environ",
        {
            "LLM_MODE": "auto",
            "LLM_LOCAL_ENABLED": "true",
            "LLM_CLOUD_FALLBACK": "true",
            "OLLAMA_BASE_URL": "http://ollama:11434/v1",
            "OLLAMA_MODEL": "qwen2.5:7b-instruct-q4_K_M",
            "OPENAI_API_KEY": "cloud-key",
            "OPENAI_MODEL": "gpt-4.1-mini",
        },
        clear=True,
    )
    @patch("backend.services.answer_generation_service.OpenAI")
    def test_cloud_is_used_when_local_llm_fails(self, openai_class):
        local_client = MagicMock()
        local_client.chat.completions.create.side_effect = RuntimeError(
            "Ollama unavailable"
        )

        cloud_response = MagicMock()
        cloud_response.choices = [MagicMock()]
        cloud_response.choices[0].message.content = "Employees receive 23 days."
        cloud_client = MagicMock()
        cloud_client.chat.completions.create.return_value = cloud_response
        openai_class.side_effect = [local_client, cloud_client]

        answer = answer_generation_service.generate_answer(
            question=self.question,
            context=self.context,
        )

        self.assertEqual(answer, "Employees receive 23 days.")
        self.assertEqual(openai_class.call_count, 2)

    @patch.dict(
        "os.environ",
        {
            "LLM_MODE": "cloud",
            "AZURE_OPENAI_ENDPOINT": "https://example.openai.azure.com/",
            "AZURE_OPENAI_API_KEY": "azure-key",
            "AZURE_OPENAI_API_VERSION": "2024-10-21",
            "AZURE_OPENAI_DEPLOYMENT": "demo-gpt4o-mini",
        },
        clear=True,
    )
    @patch("backend.services.answer_generation_service.AzureOpenAI")
    def test_azure_openai_uses_configured_deployment(self, azure_openai_class):
        response = MagicMock()
        response.choices = [MagicMock()]
        response.choices[0].message.content = "Employees receive 23 days."
        client = MagicMock()
        client.chat.completions.create.return_value = response
        azure_openai_class.return_value = client

        answer = answer_generation_service.generate_answer(
            question=self.question,
            context=self.context,
        )

        self.assertEqual(answer, "Employees receive 23 days.")
        azure_openai_class.assert_called_once_with(
            api_key="azure-key",
            azure_endpoint="https://example.openai.azure.com/",
            api_version="2024-10-21",
            timeout=30.0,
        )
        client.chat.completions.create.assert_called_once()
        self.assertEqual(
            client.chat.completions.create.call_args.kwargs["model"],
            "demo-gpt4o-mini",
        )

    @patch.dict(
        "os.environ",
        {
            "LLM_MODE": "cloud",
            "AZURE_AI_FOUNDRY_BASE_URL": (
                "https://example.services.ai.azure.com/openai/v1/"
            ),
            "AZURE_AI_FOUNDRY_API_KEY": "foundry-key",
            "AZURE_AI_FOUNDRY_DEPLOYMENT": "deepseek-deployment",
        },
        clear=True,
    )
    @patch("backend.services.answer_generation_service.OpenAI")
    def test_foundry_uses_openai_compatible_api(self, openai_class):
        response = MagicMock()
        response.choices = [MagicMock()]
        response.choices[0].message.content = "Employees receive 23 days."
        client = MagicMock()
        client.chat.completions.create.return_value = response
        openai_class.return_value = client

        answer = answer_generation_service.generate_answer(
            question=self.question,
            context=self.context,
        )

        self.assertEqual(answer, "Employees receive 23 days.")
        openai_class.assert_called_once_with(
            api_key="foundry-key",
            base_url="https://example.services.ai.azure.com/openai/v1/",
            timeout=30.0,
        )
        self.assertEqual(
            client.chat.completions.create.call_args.kwargs["model"],
            "deepseek-deployment",
        )

    @patch.dict(
        "os.environ",
        {
            "LLM_MODE": "cloud",
            "AZURE_AI_FOUNDRY_BASE_URL": (
                "https://example.services.ai.azure.com/openai/v1/"
            ),
        },
        clear=True,
    )
    @patch("backend.services.answer_generation_service.OpenAI")
    def test_foundry_requires_api_key(self, openai_class):
        with self.assertRaisesRegex(RuntimeError, "AZURE_AI_FOUNDRY_API_KEY"):
            answer_generation_service.generate_answer(
                question=self.question,
                context=self.context,
            )
        openai_class.assert_not_called()

    @patch.dict(
        "os.environ",
        {
            "LLM_MODE": "cloud",
            "AZURE_AI_FOUNDRY_BASE_URL": (
                "https://example.services.ai.azure.com/openai/v1/"
            ),
            "AZURE_AI_FOUNDRY_API_KEY": "foundry-key",
        },
        clear=True,
    )
    @patch("backend.services.answer_generation_service.OpenAI")
    def test_foundry_requires_deployment_name(self, openai_class):
        with self.assertRaisesRegex(
            RuntimeError,
            "AZURE_AI_FOUNDRY_DEPLOYMENT",
        ):
            answer_generation_service.generate_answer(
                question=self.question,
                context=self.context,
            )
        openai_class.assert_not_called()

    @patch.dict(
        "os.environ",
        {
            "LLM_MODE": "cloud",
            "AZURE_OPENAI_ENDPOINT": "https://example.openai.azure.com/",
        },
        clear=True,
    )
    @patch("backend.services.answer_generation_service.AzureOpenAI")
    def test_azure_openai_requires_api_key(self, azure_openai_class):
        with self.assertRaisesRegex(RuntimeError, "AZURE_OPENAI_API_KEY"):
            answer_generation_service.generate_answer(
                question=self.question,
                context=self.context,
            )
        azure_openai_class.assert_not_called()


if __name__ == "__main__":
    unittest.main()

