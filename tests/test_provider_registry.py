from adclaw.providers.registry import PROVIDERS, get_provider, list_providers


def test_xiaomi_provider_registered():
    provider = get_provider("xiaomi-codingplan")

    assert provider is not None
    assert provider.name == "Xiaomi"
    assert provider.default_base_url == "https://token-plan-ams.xiaomimimo.com/v1"
    assert [model.id for model in provider.models] == [
        "mimo-v2.6-pro",
        "mimo-v2.6-flash",
    ]


def test_xiaomi_provider_sorted_first():
    providers = list_providers()

    assert providers[0].id == "xiaomi-codingplan"


def test_xai_provider_uses_current_text_chat_models():
    provider = get_provider("xai")

    assert provider is not None
    assert [model.id for model in provider.models] == [
        "grok-4.7",
        "grok-4.6",
        "grok-4.5",
        "grok-build-0.1",
        "grok-4.3",
        "grok-4.20-0309-reasoning",
        "grok-4.20-0309-non-reasoning",
    ]


def test_openai_provider_includes_gpt_6_family():
    provider = get_provider("openai")

    assert provider is not None
    model_ids = [model.id for model in provider.models]
    assert model_ids[:4] == [
        "gpt-6.2-astra",
        "gpt-6.2-sol",
        "gpt-6.1-terra",
        "gpt-6-luna",
    ]
    assert "gpt-5.6-sol" in model_ids


def test_openrouter_provider_includes_current_families():
    provider = get_provider("openrouter")

    assert provider is not None
    model_ids = [model.id for model in provider.models]
    assert "openai/gpt-6.2-astra" in model_ids
    assert "openai/gpt-6.2-sol" in model_ids
    assert "openai/gpt-6-luna" in model_ids
    assert "anthropic/claude-fable-5.2" in model_ids
    assert "google/gemini-4-neon" in model_ids
    assert "moonshotai/kimi-k3.1-pro" in model_ids
    assert "z-ai/glm-5.3" in model_ids
    assert "x-ai/grok-4.7" in model_ids


def test_anthropic_provider_includes_claude_5_family():
    provider = get_provider("anthropic")

    assert provider is not None
    model_ids = [model.id for model in provider.models]
    assert model_ids[:4] == [
        "claude-fable-5-2",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
    ]


def test_gemini_provider_includes_gemini_4_family():
    provider = get_provider("gemini")

    assert provider is not None
    model_ids = [model.id for model in provider.models]
    assert model_ids[:4] == [
        "gemini-4-neon",
        "gemini-4-carbon",
        "gemini-4-hydrogen",
        "gemini-4-argon",
    ]


def test_moonshot_provider_includes_kimi_k3_1_pro():
    provider = get_provider("moonshot")

    assert provider is not None
    assert [model.id for model in provider.models] == [
        "kimi-k3.1-pro",
        "kimi-k3.1-pro-highspeed",
        "kimi-k3",
    ]


def test_zai_provider_includes_glm_5_3():
    provider = get_provider("zai")

    assert provider is not None
    assert provider.models[0].id == "glm-5.3"


def test_baseten_provider_drops_deprecated_and_adds_current():
    provider = get_provider("baseten")

    assert provider is not None
    model_ids = [model.id for model in provider.models]
    assert "moonshotai/Kimi-K3.1-Pro" in model_ids
    assert "zai-org/GLM-5.3" in model_ids
    assert "deepseek-ai/DeepSeek-V4-Pro-0813" in model_ids
    assert "deepseek-ai/DeepSeek-V3.1" not in model_ids
    assert "MiniMaxAI/MiniMax-M2.5" not in model_ids


def test_azure_openai_includes_gpt_5_6_family():
    provider = get_provider("azure-openai")

    assert provider is not None
    model_ids = [model.id for model in provider.models]
    assert model_ids[:3] == [
        "gpt-5.6-sol",
        "gpt-5.6-terra",
        "gpt-5.6-luna",
    ]


def test_aliyun_coding_plan_keeps_allowlist_and_adds_qwen37():
    """Coding Plan is an exact-string allowlist; k2.5/M2.5 still official."""
    provider = get_provider("aliyun-codingplan")

    assert provider is not None
    model_ids = [model.id for model in provider.models]
    assert "qwen3.7-plus" in model_ids
    assert "qwen3.6-plus" in model_ids
    assert "kimi-k2.5" in model_ids
    assert "MiniMax-M2.5" in model_ids
    assert "glm-5" in model_ids


def test_inception_provider_removed():
    assert "inception" not in PROVIDERS
    assert get_provider("inception") is None


def test_model_ids_unique_within_each_provider():
    for provider in PROVIDERS.values():
        model_ids = [model.id for model in provider.models]
        assert len(model_ids) == len(set(model_ids)), provider.id
