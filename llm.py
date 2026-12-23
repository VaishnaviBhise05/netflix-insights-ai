"""Tiny provider-agnostic chat helper. Free options: Groq and Google Gemini.

Providers are tried in this order when their API key is set: groq, gemini, anthropic.
Set LLM_PROVIDER to force just one. If one fails (rate limit, quota, bad key),
the next configured provider is tried automatically.
"""
import time


class LLMError(RuntimeError):
    """Raised when no configured AI provider could answer."""


PRESETS = {
    "groq": {
        "key": "GROQ_API_KEY",
        "base_url": "https://api.groq.com/openai/v1",
        "model_env": "GROQ_MODEL",
        "model": "openai/gpt-oss-120b",
    },
    "gemini": {
        "key": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model_env": "GEMINI_MODEL",
        "model": "gemini-flash-latest",
    },
    "anthropic": {
        "key": "ANTHROPIC_API_KEY",
        "model_env": "ANTHROPIC_MODEL",
        "model": "claude-sonnet-5-5",
    },
}
ORDER = ["groq", "gemini", "anthropic"]


class LLM:
    def __init__(self, get):
        """`get(name, default=None)` returns a config value (secrets or env var)."""
        self.get = get
        forced = str(get("LLM_PROVIDER") or "").lower().strip()
        names = [forced] if forced else ORDER
        self.providers = [n for n in names if n in PRESETS and get(PRESETS[n]["key"])]

    @property
    def configured(self) -> bool:
        return bool(self.providers)

    def chat(self, system: str, user: str, max_tokens: int = 1200) -> str:
        if not self.providers:
            raise LLMError("No AI key is set. Add GROQ_API_KEY or GEMINI_API_KEY (both free) to your settings.")
        errors = []
        for name in self.providers:
            try:
                return self._call(name, system, user, max_tokens)
            except LLMError as exc:
                errors.append(f"{name}: {exc}")
        raise LLMError(" | ".join(errors))

    # ---- providers ----
    def _call(self, name, system, user, max_tokens):
        preset = PRESETS[name]
        api_key = self.get(preset["key"])
        model = self.get(preset["model_env"]) or preset["model"]
        if name == "anthropic":
            return self._call_anthropic(api_key, model, system, user, max_tokens)
        return self._call_openai_compatible(name, preset["base_url"], api_key, model, system, user, max_tokens)

    def _call_openai_compatible(self, name, base_url, api_key, model, system, user, max_tokens):
        from openai import APIError, AuthenticationError, OpenAI, RateLimitError

        client = OpenAI(api_key=api_key, base_url=base_url, timeout=45, max_retries=0)
        kwargs = dict(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=max_tokens,
            temperature=0,
        )
        if name == "groq" and "gpt-oss" in model:
            kwargs["extra_body"] = {"reasoning_effort": "low"}
        for attempt in range(2):
            try:
                resp = client.chat.completions.create(**kwargs)
                text = (resp.choices[0].message.content or "").strip()
                if not text:
                    raise LLMError("empty response from the model")
                return text
            except RateLimitError:
                if attempt == 0:
                    time.sleep(4)
                    continue
                raise LLMError("free-tier rate limit reached, wait a minute and try again")
            except AuthenticationError:
                raise LLMError("the API key was rejected, check it")
            except APIError as exc:
                raise LLMError(str(exc)[:200])
        raise LLMError("request failed")

    def _call_anthropic(self, api_key, model, system, user, max_tokens):
        from anthropic import Anthropic, APIError

        try:
            resp = Anthropic(api_key=api_key).messages.create(
                model=model, max_tokens=max_tokens, system=system,
                messages=[{"role": "user", "content": user}],
            )
        except APIError as exc:
            raise LLMError(str(exc)[:200])
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
        if not text:
            raise LLMError("empty response from the model")
        return text