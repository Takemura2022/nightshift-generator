"""ルールの受け口。各部品は Rule を継承して register する。"""
from __future__ import annotations

import importlib
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar

from ..config import ConfigError
from ..model import Facility, Member, Period, RuleSpec

if TYPE_CHECKING:
    from ..build import BuildContext

RULES: dict[str, type["Rule"]] = {}

_MODULES = ("limits", "fairness", "groups", "overrides", "custom")


SELECT_MEMBERS = frozenset({"members", "groups"})
_SELECTORS = frozenset({"members", "groups", "weekdays", "categories", "types"})
LIST_PARAMS = ("members", "groups", "weekdays", "categories", "types", "by", "by_types", "dates")


class Rule(ABC):
    type: ClassVar[str]
    # 書いてよい params のキー（type・strength を除く）。None なら照合しない（独自ルールの既定）
    allowed_params: ClassVar[frozenset[str] | None] = None

    def __init__(self, spec: RuleSpec):
        self.spec = spec
        self.params = spec.params

    def validate(self, facility: Facility, period: Period) -> list[str]:
        return []

    @abstractmethod
    def apply(self, ctx: "BuildContext") -> None: ...

    def label(self) -> str:
        return self.type

    def param_issues(self) -> list[str]:
        """知らないキーと、一覧のはずが一覧でない値。"""
        from ..config import unknown_key_message
        out = []
        allowed = self.allowed_params
        if allowed is not None:
            for k in self.params:
                if k in allowed:
                    continue
                if k in _SELECTORS:  # 部品の文（validate）と同じ文にして、重ねて出さない
                    out.append(f"この部品では {k} は使えません")
                else:
                    out.append(f"{self.type} の" + unknown_key_message(k, allowed))
        for k in LIST_PARAMS:
            v = self.params.get(k)
            if v is not None and not isinstance(v, list) and (allowed is None or k in allowed):
                out.append(f"{self.type} の {k} は一覧（リスト）にしてください（例：{k}: [{v}]）")
        return out


def register(cls):
    RULES[cls.type] = cls
    return cls


def _import_builtin() -> None:
    for name in _MODULES:
        try:
            importlib.import_module(f"{__name__}.{name}")
        except ModuleNotFoundError as e:
            if e.name != f"{__name__}.{name}":
                raise


def load_rule(spec: RuleSpec) -> Rule:
    if spec.type not in RULES:
        _import_builtin()
    if spec.type not in RULES:
        raise ConfigError(
            f"{spec.source or 'ルール'}の type「{spec.type}」は部品にありません。"
            "docs/rules-catalog.md を見てください")
    return RULES[spec.type](spec)


def select_members(facility: Facility, params: dict) -> list[Member]:
    names = set(params.get("members") or [])
    groups = set(params.get("groups") or [])
    if not names and not groups:
        return [m for m in facility.members if not m.external]
    return [m for m in facility.members if m.name in names or (m.groups & groups)]


def validate_selectors(facility: Facility, params: dict) -> list[str]:
    """共通の絞り込み（categories / weekdays / types）の値を検査する。"""
    from ..calendar import WEEKDAY_CODES, Category
    out = []
    cats = {c.value for c in Category}
    bad = [c for c in (params.get("categories") or []) if c not in cats]
    if bad:
        out.append(f"categories に使えない値があります：{', '.join(map(str, bad))}（weekday・saturday・holiday から選びます）")
    bad = [w for w in (params.get("weekdays") or []) if w not in WEEKDAY_CODES]
    if bad:
        out.append(f"weekdays に使えない値があります：{', '.join(map(str, bad))}（mon〜sun から選びます）")
    ids = {st.id for st in facility.slot_types}
    bad = [t for t in (params.get("types") or []) if t not in ids]
    if bad:
        out.append(f"types に施設にない枠の種類があります：{', '.join(map(str, bad))}")
    return out


def scope_text(params: dict, type_names: dict[str, str] | None = None) -> str:
    """絞り込み（weekdays / categories / types）を日本語の短い文にする。"""
    from ..calendar import CATEGORY_JP, WEEKDAY_CODES, WEEKDAY_JP, Category
    cats = {c.value: CATEGORY_JP[c] for c in Category}
    names = type_names or {}
    parts = [WEEKDAY_JP[WEEKDAY_CODES.index(w)] for w in (params.get("weekdays") or []) if w in WEEKDAY_CODES]
    parts += [cats.get(c, str(c)) for c in (params.get("categories") or [])]
    parts += [names.get(t, str(t)) for t in (params.get("types") or [])]
    return "・".join(parts)
