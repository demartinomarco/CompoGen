from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from uml_generator.domains.models import (
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)
from uml_generator.prompts.builders import (
    JinjaChatPromptBuilder,
    JinjaTextPromptBuilder,
    PromptContext,
)


@dataclass(frozen=True)
class Sample:
    id: int
    specifications: str
    component: str | None = None


def make_config(supports_system_prompt: bool) -> ModelConfig:
    return ModelConfig(
        task_type=TaskType.GENERATION,
        prompt_format=PromptFormat.CHAT,

        model_host=ModelHost.OPENAI,
        model="test-model",
        few_shot_k=1,
        grammar_prompting=False,

        dataset_item="test-item",
        seed=42,

        supports_system_prompt=supports_system_prompt,
    )


def main() -> None:
    samples = [
        Sample(
            id=1,
            specifications=(
                "Design a library management system. Members can search books, "
                "borrow books, and return books. Librarians manage inventory "
                "and member records. The system persists catalog and loan data."
            ),
            component=(
                "@startuml\n"
                "[A] --> B\n"
                "@enduml"
            ),
        )
    ]

    root = Path("./resources/prompt/generation")

    text_builder = JinjaTextPromptBuilder(
        template_path=root / "completion.md.jinja",
        grammar_path=root / "grammar.gbnf",
    )

    chat_builder = JinjaChatPromptBuilder(
        template_path=root / Path("chat.jsonl.jinja"),
        grammar_path=root / Path("grammar.gbnf"),
    )

    context_text = PromptContext(
        task_type=TaskType.GENERATION,
        prompt_format=PromptFormat.TEXT,
        variables={
            "data": samples,
        },
    )

    context_chat = PromptContext(
        task_type=TaskType.GENERATION,
        prompt_format=PromptFormat.CHAT,
        variables={
            "data": samples,
        },
    )

    config_with_system = make_config(supports_system_prompt=True)
    config_without_system = make_config(supports_system_prompt=False)

    print("=" * 80)
    print("TEXT PROMPT")
    print("=" * 80)
    text_prompt = text_builder.build(context_text, config_with_system)
    print(text_prompt.prompt_text)
    print()

    print("=" * 80)
    print("CHAT PROMPT (supports system prompt)")
    print("=" * 80)
    chat_prompt = chat_builder.build(context_chat, config_with_system)
    for i, message in enumerate(chat_prompt.messages or [], start=1):
        print(f"[{i}] role={message.role}")
        print(message.content)
        print("-" * 80)
    print()

    print("=" * 80)
    print("CHAT PROMPT (NO system prompt support)")
    print("=" * 80)
    chat_prompt_no_system = chat_builder.build(context_chat, config_without_system)
    for i, message in enumerate(chat_prompt_no_system.messages or [], start=1):
        print(f"[{i}] role={message.role}")
        print(message.content)
        print("-" * 80)


if __name__ == "__main__":
    main()