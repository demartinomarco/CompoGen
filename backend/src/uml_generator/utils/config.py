import argparse
from pathlib import Path

from dynaconf import Dynaconf, loaders
from dynaconf.utils.boxing import DynaBox

def save_config(file_path: Path):
    data = settings.to_dict()

    loaders.write(str(file_path), DynaBox(data).to_dict())


def setup_config():
    """Setup configuration with different levels overriding each-other:
    cli-arg > .env > settings.toml
    """
    settings = Dynaconf(
        envvar_prefix="LLM",
        load_dotenv=True,
        settings_files=["./resources/configs/settings.toml"],
    )

    parser = argparse.ArgumentParser(description="LLM Query Application")

    # Add all existing settings as command-line arguments
    for key, value in settings.as_dict().items():
        if isinstance(value, dict):
            # Handle nested settings
            for subkey, subvalue in value.items():
                if isinstance(subvalue, dict):
                    for subsubkey, subsubvalue in subvalue.items():
                        arg_name = f"--{key}--{subkey}--{subsubkey}".lower()
                        parser.add_argument(
                            # TODO could parse "false" as "True"
                            arg_name, type=type(subsubvalue), default=subsubvalue
                        )
                else:
                    arg_name = f"--{key}--{subkey}".lower()
                    parser.add_argument(arg_name, type=type(subvalue), default=subvalue)
        else:
            arg_name = f"--{key}".lower()
            parser.add_argument(arg_name, type=type(value), default=value)

    args = parser.parse_args()

    # Update settings with command-line values
    for key, value in vars(args).items():
        if value is None:
            continue
        settings_key = key
        # Handle nested settings
        if "--" in key:
            settings_key = settings_key.replace("--", ".")

        settings_key = settings_key.replace("-", "_")

        settings.set(settings_key, value)

    return settings


settings = setup_config()
