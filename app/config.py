"""Settings read once from the environment (design.md §2)."""

import os
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./wishlists.db"
    dev_email: str | None = None
    dev_admin: bool = False
    site_login_url: str = "/auth/login"
    today: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        return cls(
            database_url=env.get("WISHLISTS_DATABASE_URL") or cls.database_url,
            dev_email=(env.get("WISHLISTS_DEV_EMAIL") or "").strip().lower() or None,
            dev_admin=env.get("WISHLISTS_DEV_ADMIN", "0") == "1",
            site_login_url=env.get("WISHLISTS_SITE_LOGIN_URL") or cls.site_login_url,
            today=env.get("WISHLISTS_TODAY") or None,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
