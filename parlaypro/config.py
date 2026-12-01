"""Carga de config.toml (RNF-11). Acceso por atributo; una clave que falta es un error, nunca un valor inventado."""
from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config.toml"


class Section:
    """Vista de solo lectura de una tabla TOML. `cfg.edge.min_edge_pts`."""

    __slots__ = ("_data", "_path")

    def __init__(self, data: dict[str, Any], path: str = "") -> None:
        object.__setattr__(self, "_data", data)
        object.__setattr__(self, "_path", path)

    def __getattr__(self, name: str) -> Any:
        data = object.__getattribute__(self, "_data")
        if name not in data:
            path = object.__getattribute__(self, "_path")
            raise AttributeError(f"Falta la clave de configuración '{path}{name}'")
        value = data[name]
        if isinstance(value, dict):
            return Section(value, f"{object.__getattribute__(self, '_path')}{name}.")
        return value

    def __setattr__(self, name: str, value: Any) -> None:  # inmutable
        raise AttributeError("La configuración es de solo lectura")

    def __contains__(self, name: str) -> bool:
        return name in object.__getattribute__(self, "_data")

    def keys(self):
        return object.__getattribute__(self, "_data").keys()

    def items(self):
        for k in self.keys():
            yield k, getattr(self, k)

    def to_dict(self) -> dict[str, Any]:
        return object.__getattribute__(self, "_data")


Config = Section


def load_config(path: str | os.PathLike | None = None, overrides: dict[str, Any] | None = None) -> Config:
    """Carga el TOML. `overrides` permite a los tests cambiar claves: {"edge.min_edge_pts": 3}."""
    p = Path(path or os.getenv("PARLAYPRO_CONFIG") or DEFAULT_CONFIG_PATH)
    with p.open("rb") as fh:
        data = tomllib.load(fh)
    for dotted, value in (overrides or {}).items():
        node = data
        *parents, leaf = dotted.split(".")
        for part in parents:
            node = node[part]
        if leaf not in node:
            raise KeyError(f"override de una clave inexistente: {dotted}")
        node[leaf] = value
    return Section(data)


def league_ids(cfg: Config) -> list[str]:
    return list(cfg.leagues.keys())
