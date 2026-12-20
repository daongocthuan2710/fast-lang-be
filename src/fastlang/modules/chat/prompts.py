"""The tutor's system prompt. Each answer stores the version that produced it.

To change the prompt, add tutor_prompt_v2.md and point PROMPT_VERSION at it. Never edit a version
that has been used, or stored answers no longer say what produced them.
"""

from pathlib import Path

PROMPT_VERSION = "v1"
SYSTEM_PROMPT = (
    Path(__file__).with_name(f"tutor_prompt_{PROMPT_VERSION}.md").read_text(encoding="utf-8")
)
