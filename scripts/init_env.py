from pathlib import Path
import secrets

BASE_DIR = Path(__file__).resolve().parents[1]

env_file = BASE_DIR / ".env"
example_file = BASE_DIR / ".env.example"

if env_file.exists():
    print(".env already exists. Nothing overwritten.")
else:
    content = example_file.read_text(encoding="utf-8")

    content = content.replace(
        "DJANGO_SECRET_KEY=\n",
        f"DJANGO_SECRET_KEY={secrets.token_urlsafe(64)}\n",
    )

    env_file.write_text(content, encoding="utf-8")

    print(".env created successfully.")
    print("Enter your PostgreSQL password before migrations.")