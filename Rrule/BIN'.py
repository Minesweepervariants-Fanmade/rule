from __future__ import annotations

from typing import Any, Dict, List, cast

from minesweepervariants.abs.Rrule import AbstractClueRule, AbstractClueValue
from minesweepervariants.board import Board, JSONObject, Position
from minesweepervariants.json_object import deep_unwrap
from minesweepervariants.utils.impl_obj import VALUE_QUESS
from minesweepervariants.utils.tool import get_random
from minesweepervariants.utils.value_template import (
    SingleIntValue,
    Template,
    ValueTemplate,
    is_value_template,
)

from ..sharpRule.Csharp import FakeSwitch


def _parse_rule_data(rule: str) -> tuple[str, str | None]:
    """把 "X" 或 "X:data" 拆成规则 ID 与 data。"""
    from minesweepervariants.impl.summon.summon import CONFIG

    parts = rule.split(CONFIG["delimiter"], 1)
    return parts[0], (parts[1] if len(parts) == 2 else None)


def _reconstruct_clue(
    pos: Position | None,
    clue_type: str,
    value: int,
) -> AbstractClueValue:
    """按子规则的线索类型与数值重建线索对象。"""
    from minesweepervariants.impl.impl_obj import get_value

    clue = get_value(pos, clue_type, SingleIntValue(value).json())
    if not isinstance(clue, AbstractClueValue):
        raise ValueError(f"[BIN'] 无法重建线索规则 [{clue_type}]")
    return clue


class DataBINQuote(ValueTemplate):
    """[BIN'] 线索的实际数据：两个子规则 ID、显示数值与来源下标。"""

    def __init__(
        self,
        pos: Position | None = None,
        rules: tuple[str, str] | None = None,
        value: int = 0,
        chosen: int = 0,
        is_mine: bool = False,
    ) -> None:
        super().__init__(is_mine=is_mine)
        self.pos = pos
        self.rules: tuple[str, str] = tuple(rules or ("V", "V"))  # type: ignore[assignment]
        self.value = int(value)
        self.chosen = int(chosen)
        self._cache: dict[int, AbstractClueValue] = {}

    def _template(self) -> Template:
        result = super()._template()
        result["data"] = self.value
        result["_BIN_QUOTE"] = True
        result["rules"] = list(self.rules)
        result["chosen"] = self.chosen
        return result

    @classmethod
    def try_from(
        cls,
        data: Template,
        pos: Position | None = None,
    ) -> DataBINQuote | None:
        if not data.get("_BIN_QUOTE", False):
            return None
        rules = data.get("rules")
        if not isinstance(rules, (tuple, list)) or len(rules) != 2:
            return None
        value = data.get("data")
        if not isinstance(value, int):
            return None
        chosen = data.get("chosen", 0)
        if not isinstance(chosen, int):
            chosen = 0
        return cls(
            pos,
            (cast(str, rules[0]), cast(str, rules[1])),
            value,
            chosen,
        )

    def clue(self, rule_index: int) -> AbstractClueValue:
        """取显示数值按第 rule_index 个子规则解释后的线索对象。"""
        if rule_index not in self._cache:
            self._cache[rule_index] = _reconstruct_clue(
                self.pos,
                self.rules[rule_index],
                self.value,
            )
        return self._cache[rule_index]

    def display_clue(self) -> AbstractClueValue:
        try:
            return self.clue(self.chosen)
        except Exception:
            return VALUE_QUESS


class RuleBINQuote(AbstractClueRule):
    id = "BIN'"
    name = "Binary'"
    name.zh_CN = "二叉'"
    doc = "BIN':X;Y Clue indicates values under either rule X or Y (order not fixed)"
    doc.zh_CN = "BIN':X;Y 表示线索为 X 或 Y 规则下的值"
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
                raise ValueError(f"[BIN'] 子规则必须是右线规则: {part}")
            self.rules.append(rule)

    def fill(self, board: Board) -> Board:
        if not all(self.rules):
            raise ValueError("Sub-rules for BIN' are not properly defined")

        boards = [rule.fill(board.clone()) for rule in self.rules]
        for key in board.get_interactive_keys():
            for pos, _ in board("N", key=key):
                values = [sub_board.get_value(pos) for sub_board in boards]
                if any(value is None for value in values):
                    board.set_value(pos, VALUE_QUESS)
                    continue
                chosen = get_random().randint(0, 1)
                try:
                    value = int(str(values[chosen]))
                except (TypeError, ValueError):
                    board.set_value(pos, VALUE_QUESS)
                    continue
                rule_ids = tuple(str(value_obj.id) for value_obj in values)
                board.set_value(
                    pos,
                    ValueBINQuote(pos, rule_ids, value, chosen),
                )
        return board


class ValueBINQuote(AbstractClueValue):
    id = RuleBINQuote.id

    def __init__(
        self,
        pos: Position,
        rules: tuple[str, str] | None = None,
        value: int = 0,
        chosen: int = 0,
        code: bytes | None = None,
    ) -> None:
        super().__init__(pos)
        if code is not None:
            raise ValueError("旧版 BIN' 线索数据不再支持，请重新生成题板")
        self.value = DataBINQuote(pos, rules, value, chosen)

    @classmethod
    def from_json(cls, pos: Position, data: JSONObject) -> AbstractClueValue:
        _data = deep_unwrap(data)
        if not is_value_template(_data):
            raise TypeError("value is not template")
        value = DataBINQuote.try_from(cast(Template, _data), pos)
        if value is None:
            raise ValueError("value is empty")
        return cls(pos, value.rules, value.value, value.chosen)

    def __repr__(self) -> str:
        return str(self.value.display_clue())

    def compose(self, board: Board) -> Dict:
        return self.value.display_clue().compose(board)

    def web_component(self, board: Board) -> Dict:
        return self.value.display_clue().web_component(board)

    def high_light(self, board: Board) -> List[Position]:
        positions: set[Position] = set()
        for rule_index in range(2):
            try:
                clue = self.value.clue(rule_index)
            except Exception:
                continue
            high_light = clue.high_light(board)
            if high_light:
                positions.update(high_light)
        return list(positions)

    def create_constraints(self, board: Board, switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        select1 = model.new_bool_var(f"BIN'_select1_{self.pos}")
        select2 = model.new_bool_var(f"BIN'_select2_{self.pos}")
        model.add(select1 == 0).only_enforce_if(s.Not())
        model.add(select2 == 0).only_enforce_if(s.Not())
        model.add(select1 + select2 == 1).only_enforce_if(s)

        for rule_index, select in enumerate((select1, select2)):
            try:
                clue = self.value.clue(rule_index)
            except Exception:
                model.add(select == 0).only_enforce_if(s)
                continue
            clue.create_constraints(board, FakeSwitch(select))
