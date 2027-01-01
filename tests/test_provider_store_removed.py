from adclaw.providers.models import (
    ModelSlotConfig,
    ProviderSettings,
    ProvidersData,
)
from adclaw.providers.store import _resolve_slot


def test_removed_builtin_provider_does_not_resolve():
    data = ProvidersData(
        providers={
            "inception": ProviderSettings(
                base_url="https://api.inceptionlabs.ai/v1",
                api_key="sk-x",
            ),
        },
    )

    slot = ModelSlotConfig(provider_id="inception", model="mercury-2")

    assert _resolve_slot(slot, data) is None


def test_known_builtin_provider_with_key_resolves():
    data = ProvidersData(providers={"openai": ProviderSettings(api_key="sk-x")})

    resolved = _resolve_slot(
        ModelSlotConfig(provider_id="openai", model="gpt-6.2-sol"),
        data,
    )

    assert resolved is not None
    assert resolved.provider_id == "openai"
