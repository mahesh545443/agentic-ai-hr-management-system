"""Choose the language model. Everything else in the agent is the same for every provider."""

from functools import lru_cache

from langchain_core.language_models import BaseChatModel

from agent.basic import BasicPlanner
from common.settings import Settings, get_settings

BASIC = "basic"


def provider(settings: Settings) -> str:
    if settings.llm_provider != "auto":
        return settings.llm_provider
    if settings.openai_api_key:
        return "openai"
    if settings.gemini_api_key:
        return "gemini"
    return BASIC


def model_name(settings: Settings) -> str:
    return {
        "openai": settings.openai_model,
        "gemini": settings.gemini_model,
        "compatible": settings.compatible_model,
        BASIC: "Basic mode",
    }[provider(settings)]


@lru_cache
def basic_model() -> BasicPlanner:
    return BasicPlanner()


@lru_cache
def get_model() -> BaseChatModel | BasicPlanner:
    settings = get_settings()
    choice = provider(settings)
    if choice == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=settings.openai_model,
            api_key=settings.openai_api_key,
            timeout=settings.llm_timeout_seconds,
            max_retries=2,
            use_responses_api=True,
            reasoning={"effort": settings.openai_reasoning_effort},
            # Do not keep HR conversations on OpenAI's side. The encrypted reasoning travels
            # with our own history instead, so tool chains still work.
            store=False,
            include=["reasoning.encrypted_content"],
        )
    if choice == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            api_key=settings.gemini_api_key,
            timeout=settings.llm_timeout_seconds,
            max_retries=2,
        )
    if choice == "compatible":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=settings.compatible_model,
            base_url=settings.compatible_base_url,
            api_key=settings.compatible_api_key,
            timeout=settings.llm_timeout_seconds,
            max_retries=1,
            temperature=0,
        )
    return basic_model()
