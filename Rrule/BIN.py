from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional, cast

from minesweepervariants.abs.Rrule import AbstractClueRule, AbstractClueValue
from minesweepervariants.abs.rule import AbstractValue
from minesweepervariants.board import Board, JSONObject, Position
from minesweepervariants.immutable_dict import ImmutableDict
from minesweepervariants.json_object import deep_unwrap, deep_wrap
from minesweepervariants.utils.impl_obj import VALUE_QUESS
from minesweepervariants.utils.image_template import get_row
from minesweepervariants.utils.value_template import (
    Template,
    ValueTemplate,
    is_value_template,
)
from minesweepervariants.utils.web_template import MultiNumber

from ..sharpRule.Csharp import FakeSwitch


_DEFAULT_VALUE_DATA: dict[str, Any] = {
    "type": "value",
    "data": 0,
    "_SingleValue": True,
    "_SingleNumberValue": True,
    "_SingleIntValue": True,
}


def _parse_rule_data(rule: str) -> tuple[str, str | None]:
    """把 "X" 或 "X:data" 拆成规则 ID 与 data。"""
    from minesweepervariants.impl.summon.summon import CONFIG

    parts = rule.split(CONFIG["delimiter"], 1)
    return parts[0], (parts[1] if len(parts) == 2 else None)


def _freeze_json(data: Any) -> Any:
    """把 JSONObject 归一化成可哈希/可序列化的纯 dict/list/scalar。"""
    if isinstance(data, ImmutableDict):
        data = dict(data)
    return deep_unwrap(deep_wrap(data))


def _row_display_child(element: Dict) -> Dict:
    """复制子线索渲染元素，并把顶层宽度交还横向容器分配。

    子线索的 ``compose`` 一般是 ``get_col(dummy, text, dummy)``，顶层宽度会被
    dummy 固定成 0.01。直接放进 ``get_row`` 时渲染器会把整列压成 1px，图片中
    表现为数字不显示。这里只放宽顶层约束，不改变子元素自身的排版语义。
    """
    child = deepcopy(element)
    child["width"] = "auto"
    child["dominant"] = "width"
    return child


def _reconstruct_clue(
    pos: Position | None,
    rule: str,
    value_data: Any,
) -> AbstractClueValue:
    """按保存的规则 ID 与线索模板重建子规则线索。"""
    from minesweepervariants.impl.impl_obj import get_value

    clue = get_value(pos, rule, deep_wrap(value_data))
    if not isinstance(clue, AbstractClueValue):
        raise ValueError(f"[BIN] 无法重建线索规则 [{rule}]")
    return clue


class DataBIN(ValueTemplate):
    """[BIN] 线索的实际数据：两个子规则 ID 与两个线索的完整模板。"""

    def __init__(
        self,
        pos: Position | None = None,
        rules: tuple[str, str] | None = None,
        values: tuple[Any, Any] | None = None,
        is_mine: bool = False,
    ) -> None:
        super().__init__(is_mine=is_mine)
        self.pos = pos
        self.rules: tuple[str, str] = tuple(rules or ("V", "V"))  # type: ignore[assignment]
        self.values: tuple[Any, Any] = tuple(  # type: ignore[assignment]
            _freeze_json(value) if value is not None else dict(_DEFAULT_VALUE_DATA)
            for value in (values or (_DEFAULT_VALUE_DATA, _DEFAULT_VALUE_DATA))
        )
        self._cache: dict[tuple[int, int], AbstractClueValue] = {}

    def _template(self) -> Template:
        result = super()._template()
        result["data"] = list(self.values)
        result["_BIN"] = True
        result["rules"] = list(self.rules)
        result["values"] = list(self.values)
        return result

    @classmethod
    def try_from(
        cls,
        data: Template,
        pos: Position | None = None,
    ) -> DataBIN | None:
        if not data.get("_BIN", False):
            return None
        rules = data.get("rules")
        values = data.get("values")
        if not isinstance(rules, (tuple, list)) or len(rules) != 2:
            return None
        if not isinstance(values, (tuple, list)) or len(values) != 2:
            return None
        return cls(
            pos,
            (cast(str, rules[0]), cast(str, rules[1])),
            (values[0], values[1]),
        )

    def clue(self, value_index: int, rule_index: int) -> AbstractClueValue:
        """取第 value_index 个值按第 rule_index 个子规则解释后的线索对象。"""
        key = (value_index, rule_index)
        if key not in self._cache:
            self._cache[key] = _reconstruct_clue(
                self.pos,
                self.rules[rule_index],
                self.values[value_index],
            )
        return self._cache[key]

    def _display_clues(self) -> list[AbstractClueValue]:
        clues: list[AbstractClueValue] = []
        for index in range(2):
            try:
                clues.append(self.clue(index, index))
            except Exception:
                clues.append(VALUE_QUESS)
        clues.sort(key=lambda clue: str(clue))
        return clues


class RuleBIN(AbstractClueRule):
    id = "BIN"
    name = "Binary"
    name.zh_CN = "二叉"
    doc = "BIN:X;Y Clue indicates values under two rules X and Y (order not fixed)"
    doc.zh_CN = "BIN:X;Y 表示线索为 X 与 Y 规则下的值（顺序不确定）"
    tags = ["Variant", "Local", "Number Clue", "Extensive Trial"]
    creation_time = "2026-01-02"
    author = ("", 0)

    def __init__(self, board: Board = None, data: str = "") -> None:
        super().__init__(board, data)
        # 无参数（或只写成规则 ID）时给出可验证的默认 X=Y=V，
        # 与 F/ 等组合规则的默认参数行为保持一致，不影响显式传参语义。
        parts = [part for part in (data or "").split(";") if part.strip()]
        if not parts or (data or "").strip() == self.id:
            parts = ["V", "V"]
        elif len(parts) == 1:
            parts.append("V")
        elif len(parts) > 2:
            parts = parts[:2]

        from minesweepervariants.impl.impl_obj import get_rule

        self.rules: list[AbstractClueRule] = []
        for part in parts:
            rule_id, rule_data = _parse_rule_data(part)
            rule = get_rule(rule_id)(board=board, data=rule_data)
            if not isinstance(rule, AbstractClueRule):
                raise ValueError(f"[BIN] 子规则必须是右线规则: {part}")
            self.rules.append(rule)

    def fill(self, board: Board) -> Board:
        if not all(self.rules):
            raise ValueError("Sub-rules for BIN are not properly defined")

        boards = [rule.fill(board.clone()) for rule in self.rules]
        for key in board.get_interactive_keys():
            for pos, _ in board("N", key=key):
                values = [sub_board.get_value(pos) for sub_board in boards]
                if any(value is None for value in values):
                    board.set_value(pos, VALUE_QUESS)
                    continue
                rules = tuple(str(value.id) for value in values)
                value_datas = tuple(value.json() for value in values)
                board.set_value(pos, ValueBIN(pos, rules, value_datas))
        return board


class ValueBIN(AbstractClueValue):
    id = RuleBIN.id

    def __init__(
        self,
        pos: Position,
        rules: tuple[str, str] | None = None,
        values: tuple[Any, Any] | None = None,
        code: bytes | None = None,
    ) -> None:
        super().__init__(pos)
        if code is not None:
            raise ValueError("旧版 BIN 线索数据不再支持，请重新生成题板")
        self.value = DataBIN(pos, rules, values)

    @classmethod
    def from_json(cls, pos: Position, data: JSONObject) -> AbstractClueValue:
        _data = deep_unwrap(data)
        if not is_value_template(_data):
            raise TypeError("value is not template")
        value = DataBIN.try_from(cast(Template, _data), pos)
        if value is None:
            raise ValueError("value is empty")
        return cls(pos, value.rules, value.values)

    def __repr__(self) -> str:
        return " ".join(str(clue) for clue in self.value._display_clues())

    def compose(self, board: Board) -> Dict:
        clues = self.value._display_clues()
        return get_row(*(_row_display_child(clue.compose(board)) for clue in clues))

    def web_component(self, board: Board) -> Dict:
        return MultiNumber(sorted(str(clue) for clue in self.value._display_clues()))

    def high_light(self, board: Board) -> List[Position]:
        positions: set[Position] = set()
        for value_index in range(2):
            for rule_index in range(2):
                try:
                    clue = self.value.clue(value_index, rule_index)
                except Exception:
                    continue
                high_light = clue.high_light(board)
                if high_light:
                    positions.update(high_light)
        return list(positions)

    def create_constraints(self, board: Board, switch) -> None:
        clue1 = self.value.clue(0, 0)
        clue2 = self.value.clue(1, 1)
        clue3 = self.value.clue(0, 1)
        clue4 = self.value.clue(1, 0)

        model = board.get_model()
        s = switch.get(model, self)

        select1 = model.new_bool_var(f"BIN_select1_{self.pos}")
        select2 = model.new_bool_var(f"BIN_select2_{self.pos}")
        model.add(select1 == 0).only_enforce_if(s.Not())
        model.add(select2 == 0).only_enforce_if(s.Not())
        model.add(select1 + select2 == 1).only_enforce_if(s)

        clue1.create_constraints(board, FakeSwitch(select1))
        clue2.create_constraints(board, FakeSwitch(select1))

        clue3.create_constraints(board, FakeSwitch(select2))
        clue4.create_constraints(board, FakeSwitch(select2))
