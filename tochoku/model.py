"""設定のデータ型。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from .calendar import WEEKDAY_CODES, Category, category

STRENGTH_WORDS = {"strong": 20000, "medium": 3000, "weak": 300}


@dataclass(frozen=True)
class Strength:
    hard: bool
    weight: int = 0

    @classmethod
    def parse(cls, v: str | int) -> "Strength":
        if isinstance(v, bool):
            raise ValueError(f"強さ「{v}」を解釈できません")
        if isinstance(v, int):
            return cls(hard=False, weight=v)
        if v == "hard":
            return cls(hard=True, weight=0)
        if v in STRENGTH_WORDS:
            return cls(hard=False, weight=STRENGTH_WORDS[v])
        raise ValueError(
            f"強さ「{v}」を解釈できません（hard / strong / medium / weak / 整数のどれか）"
        )


@dataclass
class RuleSpec:
    type: str
    strength: Strength
    params: dict = field(default_factory=dict)
    source: str = ""


@dataclass
class SlotType:
    id: str
    name: str
    shift: Literal["night", "day"]
    days: frozenset[str]
    count: dict[str, int]
    dates: tuple[date, ...] = ()
    ignore_gaikin: bool = False

    def occurs_on(self, d: date, holidays: set[date]) -> int:
        """その日の人数。0 なら枠なし。"""
        cat = category(d, holidays)
        hit = False
        for w in self.days:
            if w in ("weekday", "saturday", "holiday"):
                hit = cat.value == w
            elif w in WEEKDAY_CODES[:5]:
                hit = cat == Category.WEEKDAY and WEEKDAY_CODES[d.weekday()] == w
            if hit:
                break
        if hit:
            return self.count.get(cat.value, 0)
        return 1 if d in self.dates else 0


@dataclass(frozen=True, order=True)
class Slot:
    date: date
    type_id: str
    seq: int = 0


@dataclass
class Member:
    name: str
    display: str = ""
    year: int = 0
    groups: frozenset[str] = frozenset()
    slot_types: frozenset[str] | None = None
    multiplier: float = 1.0
    max_per_month: int | None = None
    max_total: int | None = None
    gaikin: frozenset[str] = frozenset()
    external: bool = False
    available_dates: frozenset[date] | None = None
    code: str | None = None
    input: Literal["form", "manual"] = "form"

    def __post_init__(self) -> None:
        if not self.display:
            self.display = self.name[:2]
        if self.external and "外部応援" not in self.groups:
            self.groups = frozenset(self.groups | {"外部応援"})


@dataclass
class GaikinSettings:
    block_same_day: bool = True
    block_day_before: bool = True


@dataclass
class FormSettings:
    mode: Literal["name", "code"] = "name"
    split_day_night: bool = False
    # 不可日の集め方：google（Googleフォーム）／excel（係が Excel の表にまとめる）／none（集めない）
    method: Literal["google", "excel", "none"] = "google"


@dataclass
class Facility:
    name: str
    slot_types: list[SlotType]
    members: list[Member]
    rules: list[RuleSpec]
    gaikin: GaikinSettings = field(default_factory=GaikinSettings)
    form: FormSettings = field(default_factory=FormSettings)


@dataclass
class Period:
    id: str
    label: str
    start: date
    end: date
    holidays_extra: list[date] = field(default_factory=list)
    holidays_internal: list[date] = field(default_factory=list)
    holidays_exclude: list[date] = field(default_factory=list)
    rules: list[RuleSpec] = field(default_factory=list)
    time_limit_sec: int = 300
    form_since: date | None = None
