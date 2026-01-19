import logging
import sys
from pathlib import Path
from datetime import datetime


class ClassNameFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # Use explicit classname if provided, otherwise fall back to logger name
        record.shortname = getattr(
            record, "classname", record.name.split(".")[-1]
        )
        return super().format(record)


def init_logger(
    run_type: str,
    log_filename: str = "run.log",
    level: int = logging.INFO,
) -> tuple[Path, str]:
    """
    Initialize logging to console and file.

    Returns:
        Path to the created run directory
    """

    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    run_dir = Path(f"./{run_type}/{timestamp}")
    run_dir.mkdir(parents=True, exist_ok=True)

    log_path = run_dir / log_filename

    formatter = ClassNameFormatter(
        fmt="%(asctime)s %(levelname)s %(shortname)s - %(message)s",
        datefmt="%Y.%m.%d %H:%M:%S",
    )

    # ---- handlers ----
    file_handler = logging.FileHandler(log_path)
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)

    # ---- root logger ----
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Avoid duplicate logs if init_logger is called more than once
    root_logger.handlers.clear()

    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)

    return run_dir, timestamp
