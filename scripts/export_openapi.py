import json
import os
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

# Schema generation does not connect to the database or use credentials. Safe non-production
# defaults keep this developer command usable before a local .env has been created.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://schema:schema@localhost/schema")
os.environ.setdefault("ROOT_ADMIN_SECRET", "openapi-generation-root-placeholder")
os.environ.setdefault("SESSION_SECRET", "openapi-generation-session-placeholder")
os.environ.setdefault("INVITATION_SIGNING_SECRET", "openapi-generation-invitation-placeholder")

from app.main import create_app  # noqa: E402


def main() -> None:
    destination = Path("docs/openapi.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
