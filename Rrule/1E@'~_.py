#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[1E@'~/] 黑暗: 1E@'/ 的变体，被雷完整挡住的格子视为雷而不是非雷。

对每个线索格 p，视野定义与 [1E@'] 完全一致：一个格子的四个角点必须都能从 p
沿直线看到（途中不被雷阻挡），该格子才算"完整看见"。只有四个角点全部被雷
挡住时，该格子才算"被完整挡住"；只要还有任意一个角点可见，就仍然按原本的
雷状态参与计算。与 [1E@'/] 不同的是，本规则把被完整挡住的格子视为雷
（即使它在答案中其实是非雷）。线索 p 自身不参与这种转换。

不同线索格之间彼此独立；两颗斜向相邻的雷夹角封死其共用格点时，视线同样
不能穿过该格点。

作者:NT (2201963934)
最后编辑时间:2026-12-02 02:11:14
"""

from __future__ import annotations

import importlib
from typing import Any, cast

from ortools.sat.python.cp_model import IntVar

from minesweepervariants.abs.Rrule import AbstractClueRule, AbstractClueValue
from minesweepervariants.board import Board, Position, JSONObject
from minesweepervariants.json_object import deep_unwrap
from minesweepervariants.utils.impl_obj import MINES_TAG
from minesweepervariants.utils.value_template import (
    SingleIntValue,
    Template,
    ValueTemplate,
    is_value_template,
)

# 复用 [1E@'/] 的遮挡几何、线索包装与代理基础设施。
_base = importlib.import_module(
    "minesweepervariants.impl.rule.Rrule.1E@'_"
)

_DEFAULT_VALUE_DATA: dict[str, Any] = _base._DEFAULT_VALUE_DATA
_parse_rule_data = _base._parse_rule_data
_freeze_json = _base._freeze_json
_corner_is_blocked = _base._corner_is_blocked


def _is_fully_occluded_dark(
    board: Board,
    clue: Position,
    target: Position,
) -> bool:
    """在答案题板上判断 target 是否被其他雷完整挡住。

    与 [1E@'/] 不同，这里不再要求 target 本身是雷：任何被完整挡住的格子
    都会在本规则中视为雷。线索自身永远不是被遮挡的目标。
    """
    if target == clue:
        return False

    board_key = clue.board_key
    size = board.get_config(board_key, "size")
    rows, cols = size.rows, size.cols
    return all(
        _corner_is_blocked(
            board, board_key, rows, cols,
            clue.row, clue.col, target.row, target.col, index,
        )
        for index in range(4)
    )


def _darken_hidden_cells(board: Board, clue: Position) -> None:
    """就地 board 中相对 clue 被完整挡住的格子改成雷。

    必须先对原始雷型一次性求出"被完整挡住"的集合，再统一改写；否则逐个
    改写会改变后续判定所依赖的雷型，而约束侧是同时对原始雷型取并集的，
    二者会不一致。
    """
    board_key = clue.board_key
    size = board.get_config(board_key, "size")
    rows, cols = size.rows, size.cols
    hidden: list[Position] = []
    for row in range(rows):
        for col in range(cols):
            target = board.get_pos(row, col, board_key)
            if target is None or target == clue:
                continue
            if _is_fully_occluded_dark(board, clue, target):
                hidden.append(target)
    for target in hidden:
        board.set_value(target, MINES_TAG)


class _DarkBoard(_base._OcclusionBoard):
    """把"被完整挡住"的格子视为雷的题板代理。

    对雷变量 / 雷值命名空间 c：
        eff(c) = value(c)   当 c 仍有一点可见
        eff(c) = 1          当 c 被完整挡住
    线索自身始终保持原来的非雷状态。可见性只由其他雷决定。
    """

    def _fully_blocked_var(
        self,
        center: Position,
        pos: Position,
    ) -> IntVar | None:
        """返回 1 表示 pos 的四个角点全部被挡住；不可能时返回 None。"""
        corner_vars = self._corner_blocker_vars(center, pos)

        # 只要有一个角点没有任何雷能挡住，pos 就不可能被完整挡住。
        if any(not blocker_vars for blocker_vars in corner_vars):
            return None

        corner_blocked: list[IntVar] = []
        for index, blocker_vars in enumerate(corner_vars):
            blocked = self._model.new_bool_var(
                f"1E@'~/_corner_blocked_{pos.board_key}_{center.row}_{center.col}"
                f"_{pos.row}_{pos.col}_{index}"
            )
            # blocked 与 OR(blocker_vars) 必须严格等价。
            self._model.add_bool_or(blocker_vars).only_enforce_if(blocked)
            for var in blocker_vars:
                self._model.add_implication(var, blocked)
            corner_blocked.append(blocked)

        fully_blocked = self._model.new_bool_var(
            f"1E@'~/_fully_blocked_{pos.board_key}_{center.row}_{center.col}"
            f"_{pos.row}_{pos.col}"
        )
        self._model.add_bool_and(corner_blocked).only_enforce_if(fully_blocked)
        self._model.add(fully_blocked == 1).only_enforce_if(corner_blocked)
        return fully_blocked

    def _active_var(
        self,
        center: Position,
        pos: Position,
        raw_var: IntVar,
    ) -> IntVar:
        """返回 1 表示 pos 在这一条线索中应被视为雷。"""
        # 线索自身不是被遮挡的目标，保持其原本的非雷状态。
        if pos == center:
            return raw_var

        fully_blocked = self._fully_blocked_var(center, pos)
        if fully_blocked is None:
            return raw_var

        active = self._model.new_bool_var(
            f"1E@'~/_active_{pos.board_key}_{center.row}_{center.col}_"
            f"{pos.row}_{pos.col}"
        )
        # active == raw_var OR fully_blocked
        self._model.add_bool_or([raw_var, fully_blocked]).only_enforce_if(active)
        self._model.add(active == 1).only_enforce_if([raw_var])
        self._model.add(active == 1).only_enforce_if([fully_blocked])
        return active

    def _effective_var(self, pos: Position, special: str) -> IntVar | None:
        resolved = self._resolve_special(special)
        if (
            self._center is None
            or pos == self._center
            or pos.board_key != self._center.board_key
            or not self._is_mine_value_special(resolved)
        ):
            return self._board.get_variable(pos, special=resolved)

        key = (pos.col, pos.row, pos.board_key, resolved)
        if key in self._cache:
            return self._cache[key]

        raw_var = self._board.get_variable(pos, special="raw")
        value_var = self._board.get_variable(pos, special=resolved)
        if raw_var is None or value_var is None:
            self._cache[key] = value_var
            return value_var

        if resolved == "raw":
            active = self._active_var(self._center, pos, raw_var)
            self._cache[key] = active
            return active

        # 雷值命名空间可能是任意整数，不能用固定小区间截断。
        eff = self._model.new_int_var(
            -10 ** 9, 10 ** 9,
            f"1E@'~/_effective_value_{pos.board_key}_{self._center.row}_"
            f"{self._center.col}_{pos.row}_{pos.col}_{resolved}",
        )
        fully_blocked = self._fully_blocked_var(self._center, pos)
        if fully_blocked is None:
            self._model.add(eff == value_var)
        else:
            self._model.add(eff == 1).only_enforce_if(fully_blocked)
            self._model.add(eff == value_var).only_enforce_if(
                fully_blocked.Not()
            )
        self._cache[key] = eff
        return eff


class Data1EAtPrimeSlashDark(ValueTemplate):
    """[1E@'~/] 线索的实际数据：X 的规则 ID / data / X 线索的完整模板。"""

    def __init__(
        self,
        pos: Position | None,
        rule: str,
        rule_data: str | None = None,
        value_data: Any = None,
        is_mine: bool = False,
    ) -> None:
        super().__init__(is_mine=is_mine)
        self.pos = pos
        self.rule = rule
        self.rule_data = rule_data
        self.value_data = (
            _freeze_json(value_data) if value_data is not None
            else dict(_DEFAULT_VALUE_DATA)
        )
        self._xobj: AbstractClueValue | None = None

    def _template(self) -> Template:
        result = super()._template()
        result["data"] = self.value_data
        result["_1EAtPrimeSlashDark"] = True
        result["rule"] = self.rule
        result["rule_data"] = self.rule_data
        result["value_data"] = self.value_data
        return result

    @classmethod
    def try_from(
        cls,
        data: Template,
        pos: Position | None = None,
    ) -> Data1EAtPrimeSlashDark | None:
        if not data.get("_1EAtPrimeSlashDark", False):
            return None
        value_data = data.get("value_data", data.get("data"))
        if value_data is None:
            value_data = dict(_DEFAULT_VALUE_DATA)
        return cls(
            pos,
            cast(str, data["rule"]),
            cast(str | None, data.get("rule_data")),
            value_data,
        )

    @property
    def xobj(self) -> AbstractClueValue:
        """重建 X 线索对象；这是显示与约束的唯一数据来源。"""
        if self._xobj is None:
            self._xobj = _base._reconstruct_x_clue(
                self.pos, self.rule, self.value_data
            )
        return self._xobj

    @property
    def xvalue(self) -> ValueTemplate | None:
        value = getattr(self.xobj, "value", None)
        return value if isinstance(value, ValueTemplate) else None

    def __repr__(self) -> str:
        text = self.xobj.__repr__()
        if text != "\x00":
            return text
        if (value := self.xvalue) is not None:
            return value.__repr__()
        return "?"

    def compose(self) -> Any:
        if (value := self.xvalue) is not None:
            return value.compose()
        return super().compose()

    def web_component(self) -> Any:
        if (value := self.xvalue) is not None:
            return value.web_component()
        return super().web_component()


class Rule1EAtPrimeSlashDark(AbstractClueRule):
    id = "1E@'~/"
    name = "Darkness"
    name.zh_CN = "黑暗"  # pyright: ignore[reportAttributeAccessIssue]
    doc = (
        "Dark: a variant of 1E@'/. For every clue, a cell whose four corner "
        "rays are all blocked by other mines is treated as a mine instead of "
        "a non-mine; a cell with any visible part keeps its original state. "
        "The clue is the X clue under this per-clue transformation."
    )
    doc.zh_CN = "黑暗：1E@'/的变体，被雷完整挡住的格子视为雷而不是非雷。"
    author = ("NT", 2201963934)
    tags = ["Variant", "Local", "Number Clue", "Construction"]
    creation_time = "2026-12-02 02:11:14"

    def __init__(self, board: Board | None = None, data: str | None = None) -> None:
        super().__init__(board, data)
        self.board = board
        # 标准用法是 1E@'~/:X；无参数时给出可验证的默认 X=V。
        xdata = data if data else "V"
        from minesweepervariants.impl.impl_obj import get_rule

        rule_id, rule_data = _parse_rule_data(xdata)
        self.xrule = get_rule(rule_id)(board=board, data=rule_data)
        if not isinstance(self.xrule, AbstractClueRule):
            raise ValueError("[1E@'~/] 的参数 X 必须是右线规则")
        self.rule_id = self.xrule.id
        self.rule_data = rule_data

    def fill(self, board: Board) -> Board:
        for key in board.get_interactive_keys():
            for pos, _ in board("N", key=key, special="raw"):
                # 每条线索独立地做一次"黑暗"遮挡，再交给 X 计算线索值
                temp = board.clone()
                _darken_hidden_cells(temp, pos)
                self.xrule.fill(temp)
                xobj = temp.get_value(pos)
                if not isinstance(xobj, AbstractClueValue):
                    raise ValueError(
                        f"[1E@'~/] 线索 [{self.rule_id}] 没有在 {pos} 产生线索值"
                    )
                board.set_value(pos, Value1EAtPrimeSlashDark(
                    pos,
                    rule=self.rule_id,
                    rule_data=self.rule_data,
                    value_data=xobj.json(),
                ))
        return board

    def create_constraints(self, board: Board, switch) -> None:
        """所有实际约束都由线索对象 Value1EAtPrimeSlashDark 构造。"""
        return None


class Value1EAtPrimeSlashDark(AbstractClueValue):
    id = Rule1EAtPrimeSlashDark.id

    def __init__(
        self,
        pos: Position,
        count: int | None = None,
        rule: str = "V",
        rule_data: str | None = None,
        value_data: Any = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__(pos, *args, **kwargs)
        self.pos = pos
        self.rule = rule
        self.rule_data = rule_data
        if value_data is None and count is not None:
            value_data = {**_DEFAULT_VALUE_DATA, "data": count}
            # 参数 X 可以是任意右线规则（如 2A）；这些规则的线索值模板
            # 除了 data 外还需要 value_type（如 2A 的区域/分组类型）。
            from minesweepervariants.impl.impl_obj import get_rule

            x_rule = get_rule(self.rule)(board=None, data=self.rule_data)
            x_flag = getattr(x_rule, "flag", None)
            if isinstance(x_flag, int):
                value_data["value_type"] = x_flag
        self.value = Data1EAtPrimeSlashDark(pos, rule, rule_data, value_data)

    @property
    def count(self) -> int:
        """兼容旧调用：尽可能返回 X 线索的数值，非数字线索返回 0。"""
        xobj = self.value.xobj
        count = getattr(xobj, "count", None)
        if isinstance(count, int) and not isinstance(count, bool):
            return count
        value = getattr(xobj, "value", None)
        if isinstance(value, SingleIntValue):
            return int(value.value)
        return 0

    @classmethod
    def from_json(cls, pos: Position, data: JSONObject) -> AbstractClueValue:
        _data = deep_unwrap(data)
        if not is_value_template(_data):
            raise TypeError("value is not template")
        value = Data1EAtPrimeSlashDark.try_from(cast(Template, _data), pos)
        if value is None:
            raise ValueError("value is empty")
        return cls(
            pos,
            rule=value.rule,
            rule_data=value.rule_data,
            value_data=value.value_data,
        )

    def _x_clue(self) -> AbstractClueValue:
        """返回按保存的 X 规则与完整模板重建的线索对象。"""
        return self.value.xobj

    def compose(self, board: Board) -> Any:
        """非数字线索必须沿用 X 自己的图形组件，而不是退化成 repr 文本。"""
        return self._x_clue().compose(board)

    def web_component(self, board: Board) -> Any:
        return self._x_clue().web_component(board)

    def high_light(self, board: Board) -> list[Position]:
        temp = board.clone()
        _darken_hidden_cells(temp, self.pos)
        return self._x_clue().high_light(temp)

    def invalid(self, board: Board) -> bool:
        temp = board.clone()
        _darken_hidden_cells(temp, self.pos)
        return self._x_clue().invalid(temp)

    def create_constraints(self, board: Board, switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        # X 的约束需要作用在"黑暗遮挡后"的雷变量上，并统一由本线索的开关控制。
        from minesweepervariants.impl.rule.sharpRule.Csharp import FakeSwitch

        proxy = _DarkBoard(board, self.pos)
        # 某些 X 规则（如 2A）会在 rule 级 create_constraints 中注册并约束
        # 辅助变量，这些变量必须基于本线索遮挡后的雷型、在本代理内单独构造。
        from minesweepervariants.abs.rule import AbstractRule
        from minesweepervariants.impl.impl_obj import get_rule

        if (
            get_rule(self.rule).create_constraints
            is not AbstractRule.create_constraints
        ):
            _base._reconstruct_x_rule(
                board, self.rule, self.rule_data
            ).create_constraints(proxy, FakeSwitch(s))
        self._x_clue().create_constraints(proxy, FakeSwitch(s))
