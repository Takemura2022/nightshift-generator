"""独自ルールの読み込み：type: custom, module: custom_rules.xxx, class: クラス名。"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

from ..config import ConfigError
from ..model import Facility, Period, RuleSpec
from . import Rule, register

_HELP = "docs/custom-rules.md を見てください"


def _ensure_repo_root_importable() -> None:
    """リポジトリ直下（custom_rules/ のある場所）を import できるようにする。"""
    for root in (Path.cwd(), Path(__file__).resolve().parents[2]):
        if (root / "custom_rules").is_dir() and str(root) not in sys.path:
            sys.path.append(str(root))


def load_custom_class(module: str, cls_name: str) -> type[Rule]:
    if not str(module).startswith("custom_rules."):
        raise ConfigError(
            f"独自ルールの module「{module}」は custom_rules. で始めてください"
            f"（例：custom_rules.my_rule）。独自ルールのファイルは custom_rules/ に置きます。{_HELP}")
    _ensure_repo_root_importable()
    try:
        mod = importlib.import_module(module)
    except Exception as e:  # noqa: BLE001  利用者のファイルの構文エラー等も含めて案内する
        raise ConfigError(
            f"独自ルールのモジュール「{module}」を読み込めません"
            f"（{type(e).__name__}: {e}）。ファイル {module.replace('.', '/')}.py を確認してください。{_HELP}") from e
    cls = getattr(mod, cls_name, None)
    if cls is None:
        raise ConfigError(f"モジュール「{module}」にクラス「{cls_name}」がありません。{_HELP}")
    if not (isinstance(cls, type) and issubclass(cls, Rule) and cls is not Rule):
        raise ConfigError(f"「{module}.{cls_name}」は Rule を継承したクラスではありません。{_HELP}")
    return cls


@register
class Custom(Rule):
    """module / class で指定したクラスに処理を渡す。ほかの params はそのクラスへ渡る。"""
    type = "custom"

    def __init__(self, spec: RuleSpec):
        super().__init__(spec)
        p = spec.params
        if not p.get("module") or not p.get("class"):
            raise ConfigError(f"{spec.source or 'ルール'}の custom には module と class を指定してください。{_HELP}")
        cls = load_custom_class(str(p["module"]), str(p["class"]))
        inner_params = {k: v for k, v in p.items() if k not in ("module", "class")}
        self.inner = cls(RuleSpec(cls.__dict__.get("type", p["class"]), spec.strength, inner_params, spec.source))

    def validate(self, facility: Facility, period: Period) -> list[str]:
        return self.inner.validate(facility, period)

    def param_issues(self) -> list[str]:
        """module / class 以外のキーは、内側のクラスが allowed_params を持つときだけ照合する。"""
        return self.inner.param_issues()

    def label(self) -> str:
        return self.inner.label()

    def apply(self, ctx) -> None:
        self.inner.apply(ctx)
