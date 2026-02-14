from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ldap_servers: str = Field(
        default="10.253.47.115:389,10.253.47.120:389",
        description="Comma-separated LDAP host:port entries.",
    )
    ldap_base_dn: str = Field(default="DC=kingstar,DC=com")
    ldap_bind_dn: str = Field(default="CN=ldap,CN=Users,DC=kingstar,DC=com")
    ldap_bind_user: str = Field(default="ldap@kingstar.com")
    ldap_bind_password: str = Field(default="Kayak2018!")

    local_auth_enabled: bool = Field(default=True)
    local_users: str = Field(
        default="admin:ChangeMe123",
        description="Local users in the format user1:pass1,user2:sha256$<sha256_hex>",
    )

    auth_mode: str = Field(
        default="both",
        description="Auth mode: local | ad | both",
    )

    jwt_secret: str = Field(default="please-change-me")
    jwt_algorithm: str = Field(default="HS256")
    jwt_exp_minutes: int = Field(default=480)

    auth_excluded_paths: str = Field(
        default="/health,/auth/login,/auth/ad/login,/auth/local/login,/docs,/openapi.json,/redoc"
    )

    def parsed_ldap_servers(self) -> list[tuple[str, int]]:
        servers: list[tuple[str, int]] = []
        for item in self.ldap_servers.split(","):
            host_port = item.strip()
            if not host_port:
                continue
            if ":" in host_port:
                host, port_str = host_port.rsplit(":", 1)
                port = int(port_str)
            else:
                host, port = host_port, 389
            servers.append((host.strip(), port))
        return servers

    def parsed_excluded_paths(self) -> set[str]:
        return {p.strip() for p in self.auth_excluded_paths.split(",") if p.strip()}

    def auth_mode_normalized(self) -> str:
        return (self.auth_mode or "both").strip().lower()

    def is_provider_enabled(self, provider: str) -> bool:
        mode = self.auth_mode_normalized()
        provider = (provider or "").strip().lower()
        if provider not in {"ad", "local"}:
            return False
        if mode == "both":
            return True
        return mode == provider

    def parsed_local_users(self) -> dict[str, str]:
        users: dict[str, str] = {}
        for item in self.local_users.split(","):
            pair = item.strip()
            if not pair or ":" not in pair:
                continue
            username, password = pair.split(":", 1)
            username = username.strip()
            password = password.strip()
            if username:
                users[username] = password
        return users


settings = Settings()
