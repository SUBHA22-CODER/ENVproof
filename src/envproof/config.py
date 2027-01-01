"""Optional settings in ``.envproof.toml`` or ``[tool.envproof]`` in pyproject.toml."""

from __future__ import annotations

import re
import tomllib
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator

from envproof.errors import ConfigError
from envproof.source import SourceTree

DebianPackage = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9+.\-]{1,80}$")]
VersionText = Annotated[str, StringConstraints(pattern=r"^\d{1,2}(\.\d{1,3}){0,2}$")]
ImageName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-zA-Z0-9._/:@\-]{0,200}$")]


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    python: VersionText | None = None
    node: VersionText | None = None
    image: ImageName | None = None
    install: list[str] | None = None
    test: str | None = None
    build: str | None = None
    system_packages: list[DebianPackage] = Field(default_factory=list, max_length=50)
    env: dict[str, str] = Field(default_factory=dict)
    test_network: bool = False
    install_timeout: int = Field(default=900, ge=10, le=3600)
    test_timeout: int = Field(default=900, ge=10, le=3600)
    ignore: list[str] = Field(default_factory=list)

    @field_validator("env")
    @classmethod
    def _names(cls, value: dict[str, str]) -> dict[str, str]:
        for name in value:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                raise ValueError(f"{name!r} is not an environment variable name")
        return value


def load(tree: SourceTree) -> Config:
    raw: dict[str, Any] = {}
    origin = ".envproof.toml"
    try:
        if text := tree.read(".envproof.toml"):
            raw = tomllib.loads(text)
        elif text := tree.read("pyproject.toml"):
            origin = "pyproject.toml [tool.envproof]"
            raw = _tool_table(text)
        return Config.model_validate(raw)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{origin} is not valid TOML: {error}") from error
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise ConfigError(f"{origin}: {where}: {first['msg']}") from error


def _tool_table(text: str) -> dict[str, Any]:
    try:
        table = tomllib.loads(text).get("tool", {}).get("envproof", {})
    except tomllib.TOMLDecodeError:
        return {}  # the install phase reports a broken pyproject with better context
    return table if isinstance(table, dict) else {}
