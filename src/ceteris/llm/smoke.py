"""Live check that the configured provider and key work. Prints no key material.

uv run python -m ceteris.llm.smoke
"""

from pydantic import BaseModel

from ceteris.config import load_config
from ceteris.llm.provider import complete_json
from ceteris.llm.settings import make_provider
from ceteris.paths import config_path


class _Probe(BaseModel):
    treatment: str
    outcome: str


def main() -> None:
    cfg = load_config(config_path()).llm
    provider = make_provider(
        cfg.provider, cfg.model, fallback=cfg.fallback, fallback_model=cfg.fallback_model
    )
    res = complete_json(
        provider,
        system="Extract the causal question. Use short snake_case column-style names.",
        prompt="Did sending the women's e-mail campaign increase website visits?",
        schema=_Probe,
    )
    print(
        f"OK {res.model}: {res.value.model_dump()} | attempts {res.attempts} | "
        f"tokens in {res.input_tokens}, out {res.output_tokens}"
    )


if __name__ == "__main__":
    main()
