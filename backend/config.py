from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    secret_key: str = "dev-secret-change-in-prod"
    upload_dir: str = "/app/uploads"
    max_file_size: int = 20971520  # 20MB
    max_image_size: int = 3145728  # 3MB
    dev_mode: bool = True

    class Config:
        env_file = ".env"


settings = Settings()
