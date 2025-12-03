import os

from uml_generator.utils.chat_message import Message


def get_examples(dates: list[str]) -> list[tuple[Message, Message]]:
    return [get_example(date) for date in dates]


def get_example(date: str) -> tuple[Message, Message]:
    return examples[date]


def load_examples(location: str) -> dict[str, tuple[Message, Message]]:
    example_files = {}
    # Iterate through all subdirectories in the location
    for subdir_name in os.listdir(location):
        subdir_path = os.path.join(location, subdir_name)

        if not os.path.isdir(subdir_path):
            continue

        system_spec_file = os.path.join(subdir_path, "system_specifications.txt")
        component_diagram_file = os.path.join(subdir_path, "component_diagram.txt")

        if not os.path.exists(system_spec_file) or not os.path.exists(
            component_diagram_file
        ):
            continue

        with open(system_spec_file, "r", encoding="utf-8") as f:
            system_spec_content = f.read().strip()

        with open(component_diagram_file, "r", encoding="utf-8") as f:
            component_diagram_content = f.read().strip()

        # Create Message instances and add to examples array
        if system_spec_content and component_diagram_content:
            user_message = Message.user(system_spec_content)
            assistant_message = Message.assistant(component_diagram_content)
            example_files[subdir_name] = (user_message, assistant_message)

    return example_files

examples: dict[str, tuple[Message, Message]] = load_examples("./resources/datasets/polimi/")