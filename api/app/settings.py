from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    #database_url: str
    OPENROUTER_KEY: str
    #debug: bool = False

    # Loads local .env during development; Docker env vars override these automatically
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()