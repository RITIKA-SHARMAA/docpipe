"""Create the jobs table from the models.

    python -m scripts.init_db

Placeholder until Alembic migrations exist.
"""

from app.config import get_settings
from app.db import create_all


def main() -> None:
    settings = get_settings()
    create_all()
    print(f"schema created on {settings.database_url}")


if __name__ == "__main__":
    main()
