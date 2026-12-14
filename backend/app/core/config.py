import os

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class DatabaseSettings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    host: str = Field(default="127.0.0.1", validation_alias="DB_HOST")
    port: int = Field(default=5432, ge=1, le=65535, validation_alias="DB_PORT")
    name: str = Field(default="datadev", validation_alias="DB_NAME")
    user: str = Field(default="datadev", validation_alias="DB_USER")
    password: SecretStr = Field(min_length=1, validation_alias="DB_PASSWORD")


def load_database_settings() -> DatabaseSettings:
    return DatabaseSettings.model_validate(dict(os.environ))


class DeepSeekSettings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    model: str = Field(default="deepseek-flash", min_length=1, max_length=255, validation_alias="DEEPSEEK_MODEL")
    api_key: SecretStr = Field(default=SecretStr(""), validation_alias="DEEPSEEK_API_KEY")

    @property
    def configured(self) -> bool:
        return bool(self.api_key.get_secret_value().strip())


def load_deepseek_settings() -> DeepSeekSettings:
    return DeepSeekSettings.model_validate(dict(os.environ))


class CodeGenerationSettings(DeepSeekSettings):
    model: str = Field(default="deepseek-flash", min_length=1, max_length=255, validation_alias="DEEPSEEK_CODE_MODEL")


def load_code_generation_settings() -> CodeGenerationSettings:
    return CodeGenerationSettings.model_validate(dict(os.environ))


class DiagnosisLimits(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    context_tokens: int = Field(default=64000, gt=15000, validation_alias="DEEPSEEK_DIAGNOSIS_CONTEXT_TOKENS")
    input_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False, validation_alias="DEEPSEEK_DIAGNOSIS_INPUT_USD_PER_MILLION")
    output_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False, validation_alias="DEEPSEEK_DIAGNOSIS_OUTPUT_USD_PER_MILLION")


def load_diagnosis_limits() -> DiagnosisLimits:
    return DiagnosisLimits.model_validate({key: value for key, value in os.environ.items()
                                           if key.startswith("DEEPSEEK_DIAGNOSIS_") and value.strip()})
