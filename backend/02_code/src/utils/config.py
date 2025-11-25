
from dynaconf import Dynaconf

settings = Dynaconf(
    envvar_prefix="LLM",
    load_dotenv=True,
    settings_files=['settings.toml'],
)

# `envvar_prefix` = export envvars with `export LLM_FOO=bar`.
# `settings_files` = Load these files in the order.
