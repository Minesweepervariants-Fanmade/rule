#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[F/]对称抵消: F/:X 把 X 线索改造成"以本线索为中心的对称抵消"版本。

对每个线索格 p，以 p 为中心：任意一对中心对称的格子 c 与 2p-c 如果同时为雷，
则在这一条线索的计算中二者都视为非雷；不同线索格之间彼此独立。
线索展示与约束都使用 X 规则在该(逐线索独立修改过的)雷型下的线索值。
支持任意右线线索：F/ 保存的是 X 线索对象的完整数据，而不是只保存数字。

作者:饿魔茶茶 (3507742359)
最后编辑时间:2026-11-30
"""

from __future__ import annotations

from typing import Any, Iterator, cast

from ortools.sat.python.cp_model import IntVar

from minesweepervariants.abs.Rrule import AbstractClueRule, AbstractClueValue
from minesweepervariants.board import Board, Position, JSONObject
from minesweepervariants.immutable_dict import ImmutableDict
from minesweepervariants.json_object import deep_unwrap, deep_wrap
from minesweepervariants.utils.value_template import (
    SingleIntValue,
    Template,
    ValueTemplate,
    is_value_template,
)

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


def _symmetric_pos(center: Position, dcol: int, drow: int) -> Position:
    return Position(center.col + dcol, center.row + drow, center.board_key)


def _cancel_symmetric_pairs(board: Board, center: Position) -> None:
    """就地删除 board 中所有以 center 为中心、成对出现的雷。"""
    key = center.board_key
    bound = board.boundary(key)
    for dcol in range(-bound.col, bound.col + 1):
        for drow in range(-bound.row, bound.row + 1):
            # 每对只处理一次，且跳过中心自身
            if (dcol, drow) <= (-dcol, -drow):
                continue
            pos0 = _symmetric_pos(center, dcol, drow)
            pos1 = _symmetric_pos(center, -dcol, -drow)
            if not board.is_valid(pos0) or not board.is_valid(pos1):
                continue
            if (board.get_type(pos0, special="raw") == "F" and
                    board.get_type(pos1, special="raw") == "F"):
                board.set_value(pos0, None)
                board.set_value(pos1, None)


def _reconstruct_x_clue(
    pos: Position | None,
    rule: str,
    value_data: Any,
) -> AbstractClueValue:
    """按保存的规则数据与线索模板原样重建 X 线索对象。"""
    from minesweepervariants.impl.impl_obj import get_rule, get_value
    rule_id = get_rule(rule).id
    # deep_wrap 会把内层 list 转成 tuple，避免框架 deep_unwrap 对 list 返回 None。
    data = deep_wrap(value_data)
    clue = get_value(pos, rule_id, data)
    if not isinstance(clue, AbstractClueValue):
        raise ValueError(f"[F/] 无法重建线索规则 [{rule}]")
    return clue


class _MirrorBoard:
    """
    题板代理：把原始雷变量替换成"以 center 为中心的对称抵消"后的有效变量。

    对雷变量 / 雷值命名空间 c，只有当 c 与其镜像格都是雷时才成对抵消：
        eff(c) = value(c)           当 c 与 mirror(c) 不同时为雷
        eff(c) = 0                  当 c 与 mirror(c) 同时为雷
    中心格 mirror(c) == c 不构成“一对”格子，因此保持原值。
    其余接口全部委托给原题板，因此可以直接复用 X 线索对象的约束构造逻辑。
    """

    def __init__(
        self,
        board: Board | None = None,
        center: Position | None = None,
    ) -> None:
        # 某些 X 规则（如 1E@）会用 board.__class__() 建造临时空板，
        # 因此这里必须允许无参构造；center=None 时代理退化为普通 Board。
        if board is None:
            board = Board()
        self._board = board
        self._center = center
        self._model = board.get_model()
        self._cache: dict[tuple[int, int, str | None, str], IntVar | None] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._board, name)

    def __getitem__(self, pos: Position) -> Any:
        return self._board[pos]

    def __setitem__(self, pos: Position, value: Any) -> None:
        self._board[pos] = value

    def __contains__(self, item: str) -> bool:
        return item in self._board

    def _is_mine_value_special(self, special: str) -> bool:
        if special in ("", "raw"):
            return True
        return (
            self._board.has_type_special(special)
            or self._board.has_variable_special(special)
        )

    def _effective_var(self, pos: Position, special: str) -> IntVar | None:
        if (
            self._center is None
            or pos.board_key != self._center.board_key
            or not self._is_mine_value_special(special)
        ):
            return self._board.get_variable(pos, special=special)

        key = (pos.col, pos.row, pos.board_key, special)
        if key in self._cache:
            return self._cache[key]

        raw_var = self._board.get_variable(pos)
        value_var = self._board.get_variable(pos, special=special)
        if raw_var is None or value_var is None:
            self._cache[key] = value_var
            return value_var

        mirror = Position(
            2 * self._center.col - pos.col,
            2 * self._center.row - pos.row,
            pos.board_key,
        )
        if mirror == pos or not self._board.is_valid(mirror):
            self._cache[key] = value_var
            return value_var
        mirror_var = self._board.get_variable(mirror)
        if mirror_var is None:
            self._cache[key] = value_var
            return value_var

        # cancel 只在“本格与镜像格同时为雷”时为真；这与 fill() 中
        # _cancel_symmetric_pairs 的判定完全一致。
        cancel = self._model.new_bool_var("F/_cancel")
        self._model.add(cancel == 1).only_enforce_if([raw_var, mirror_var])
        self._model.add(cancel == 0).only_enforce_if(raw_var.Not())
        self._model.add(cancel == 0).only_enforce_if(mirror_var.Not())

        if special in ("", "raw"):
            eff = self._model.new_bool_var("F/_effective")
        else:
            # 雷值命名空间可能是任意整数，不能用固定小区间截断。
            eff = self._model.new_int_var(-10 ** 9, 10 ** 9, "F/_effective_value")
        self._model.add(eff == value_var).only_enforce_if(cancel.Not())
        self._model.add(eff == 0).only_enforce_if(cancel)
        self._cache[key] = eff
        return eff

    def get_variable(self, pos: Position, special: str = "") -> IntVar | None:
        return self._effective_var(pos, special)

    def batch(
        self,
        positions: Any,
        mode: str,
        drop_none: bool = False,
        *args: Any,
        **kwargs: Any,
    ) -> list[Any]:
        special = kwargs.get("special", args[0] if args else "")
        if mode in ("var", "variable") and self._is_mine_value_special(special):
            result: list[Any] = []
            for pos in positions:
                if drop_none and not self._board.in_bounds(pos):
                    continue
                var = self.get_variable(pos, special)
                if var is None and drop_none:
                    continue
                result.append(var)
            return result
        return self._board.batch(
            positions, mode, drop_none=drop_none, *args, **kwargs
        )

    def __call__(
        self,
        target: str = "always",
        mode: str = "none",
        key: str | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> Iterator[tuple[Position, Any]]:
        special = kwargs.get("special", args[0] if args else "")
        if mode in ("var", "variable") and self._is_mine_value_special(special):
            for pos, _ in self._board(target, mode="pos", key=key, *args, **kwargs):
                var = self.get_variable(pos, special)
                if var is not None:
                    yield pos, var
        else:
            yield from self._board(target, mode=mode, key=key, *args, **kwargs)


class DataFSlash(ValueTemplate):
    """[F/] 线索的实际数据：X 的规则 ID / data / X 线索的完整模板。"""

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
        result["_FSlash"] = True
        result["rule"] = self.rule
        result["rule_data"] = self.rule_data
        result["value_data"] = self.value_data
        return result

    @classmethod
    def try_from(
        cls,
        data: Template,
        pos: Position | None = None,
    ) -> DataFSlash | None:
        if not data.get("_FSlash", False):
            # 兼容把普通右线线索直接当成 X=V 的旧数据
            return cls(pos, "V", None, data)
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
            self._xobj = _reconstruct_x_clue(self.pos, self.rule, self.value_data)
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


class RuleFSlash(AbstractClueRule):
    id = "F/"
    name = "FSlash"
    name.zh_CN = "对称抵消"
    doc = (
        "F/:X. For every clue, centered on that cell: if two centrally symmetric "
        "cells are both mines, both count as non-mines for that clue only. "
        "The clue is the X clue under this per-clue transformation."
    )
    doc.zh_CN = (
        "F/:X。对于每个线索，以该线索为中心：如果两个中心对称的格子都为雷，"
        "则在这一条线索中二者都视为非雷，此时显示 X 线索。不同线索格之间独立。"
    )
    author = ("饿魔茶茶", 3507742359)
    tags = ["Variant", "Local", "Number Clue", "Construction"]
    creation_time = "2026-11-30"

    def __init__(self, board: Board = None, data: str | None = None) -> None:
        super().__init__(board, data)
        self.board = board
        # 标准用法是 F/:X；无参数时给出可验证的默认 X=V，不影响显式传参语义。
        xdata = data if data else "V"
        from minesweepervariants.impl.impl_obj import get_rule
        rule_id, rule_data = _parse_rule_data(xdata)
        self.xrule = get_rule(rule_id)(board=board, data=rule_data)
        if not isinstance(self.xrule, AbstractClueRule):
            raise ValueError("[F/] 的参数 X 必须是右线规则")
        self.rule_id = self.xrule.id
        self.rule_data = rule_data

    def fill(self, board: Board) -> Board:
        for pos, _ in board("N"):
            # 每条线索独立地做一次对称抵消，再交给 X 计算线索值
            temp = board.clone()
            _cancel_symmetric_pairs(temp, pos)
            self.xrule.fill(temp)
            xobj = temp.get_value(pos)
            board.set_value(pos, ValueFSlash(
                pos,
                rule=self.rule_id,
                rule_data=self.rule_data,
                value_data=xobj.json(),
            ))
        return board

    def create_constraints(self, board: Board, switch) -> None:
        """所有实际约束都由线索对象 ValueFSlash 构造。"""
        return None


class ValueFSlash(AbstractClueValue):
    id = RuleFSlash.id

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
        self.value = DataFSlash(pos, rule, rule_data, value_data)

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
        value = DataFSlash.try_from(cast(Template, _data), pos)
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
        _cancel_symmetric_pairs(temp, self.pos)
        return self._x_clue().high_light(temp)

    def invalid(self, board: Board) -> bool:
        temp = board.clone()
        _cancel_symmetric_pairs(temp, self.pos)
        return self._x_clue().invalid(temp)

    def create_constraints(self, board: Board, switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        # X 的约束需要作用在"抵消后"的雷变量上，并统一由本线索的开关控制。
        from minesweepervariants.impl.rule.sharpRule.Csharp import FakeSwitch
        proxy = _MirrorBoard(board, self.pos)
        self._x_clue().create_constraints(proxy, FakeSwitch(s))
