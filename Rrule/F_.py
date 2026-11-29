#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[F/]对称抵消: F/:X 把 X 线索改造成"以本线索为中心的对称抵消"版本。

对每个线索格 p，以 p 为中心：任意一对中心对称的格子 c 与 2p-c 如果同时为雷，
则在这一条线索的计算中二者都视为非雷；不同线索格之间彼此独立。
线索的展示值以及约束都使用 X 规则在该(逐线索独立修改过的)雷型下的线索值。

作者:饿魔茶茶 (3507742359)
最后编辑时间:2026-11-30
"""

from __future__ import annotations

from typing import Any, Iterator, cast

from ortools.sat.python.cp_model import IntVar

from minesweepervariants.abs.Rrule import AbstractClueRule, AbstractClueValue
from minesweepervariants.abs.rule import AbstractValue
from minesweepervariants.board import Board, Position, JSONObject
from minesweepervariants.immutable_dict import ImmutableDict
from minesweepervariants.json_object import deep_unwrap, deep_wrap
from minesweepervariants.utils.value_template import (
    SingleIntValue,
    Template,
    is_value_template,
)


def _parse_rule_data(rule: str) -> tuple[str, str | None]:
    """把 "X" 或 "X:data" 拆成规则 ID 与 data。"""
    from minesweepervariants.impl.summon.summon import CONFIG
    parts = rule.split(CONFIG["delimiter"], 1)
    return parts[0], (parts[1] if len(parts) == 2 else None)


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
                # None 表示普通非雷格(N)，与出题流程清空问号后的状态一致
                board.set_value(pos0, None)
                board.set_value(pos1, None)


def _clue_count(obj: AbstractValue | None) -> int:
    """从 X 线索对象中提取数值（X 必须是数字线索规则）。"""
    value = getattr(obj, "value", None)
    if isinstance(value, SingleIntValue):
        return int(value.value)
    count = getattr(obj, "count", None)
    if isinstance(count, int) and not isinstance(count, bool):
        return count
    raise ValueError("[F/] 的参数 X 必须产生数字线索")


class _MirrorBoard:
    """
    题板代理：把原始雷变量替换成"以 center 为中心的对称抵消"后的有效雷变量。

    e(c) = mine(c) AND NOT mine(2*center-c)，成对雷同时消失。
    其余接口全部委托给原题板，因此可以直接复用 X 线索对象的约束构造逻辑。
    """

    def __init__(self, board: Board, center: Position) -> None:
        self._board = board
        self._center = center
        self._model = board.get_model()
        self._cache: dict[tuple[int, int, str | None], IntVar | None] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._board, name)

    def _effective_var(self, pos: Position, special: str) -> IntVar | None:
        if special not in ("", "raw") or pos.board_key != self._center.board_key:
            return self._board.get_variable(pos, special=special)

        key = (pos.col, pos.row, pos.board_key)
        if key in self._cache:
            return self._cache[key]

        var = self._board.get_variable(pos)
        if var is None:
            self._cache[key] = None
            return None

        mirror = Position(
            2 * self._center.col - pos.col,
            2 * self._center.row - pos.row,
            pos.board_key,
        )
        if not self._board.is_valid(mirror):
            # 没有对称伙伴，保持原值
            self._cache[key] = var
            return var

        mvar = self._board.get_variable(mirror)
        if mvar is None:
            self._cache[key] = var
            return var

        eff = self._model.new_bool_var("F/_effective")
        if mirror == pos:
            # 中心自对称：按规则定义必然抵消为 0
            self._model.add(eff == 0)
        else:
            self._model.add(eff == var).only_enforce_if(mvar.Not())
            self._model.add(eff == 0).only_enforce_if(mvar)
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
        special = kwargs.get("special", "")
        if mode in ("var", "variable") and special in ("", "raw"):
            result: list[Any] = []
            for pos in positions:
                var = self.get_variable(pos, special)
                if var is None:
                    if drop_none:
                        continue
                    result.append(None)
                else:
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
        special = kwargs.get("special", "")
        if mode in ("var", "variable") and special in ("", "raw"):
            for pos, _ in self._board(target, mode="pos", key=key, *args, **kwargs):
                var = self.get_variable(pos, special)
                if var is not None:
                    yield pos, var
        else:
            yield from self._board(target, mode=mode, key=key, *args, **kwargs)


class DataFSlash(SingleIntValue):
    """[F/] 线索的实际数据：X 规则 ID、X 的 data、X 线索的原始模板与数值。"""

    def __init__(
        self,
        count: int,
        rule: str,
        rule_data: str | None = None,
        value_data: Any = None,
    ) -> None:
        super().__init__(count)
        self.count = count
        self.rule = rule
        self.rule_data = rule_data
        # 保存 X 线索对象的完整模板，以便原样重建 X 线索（含其私有元数据）
        if value_data is None:
            self.value_data = {
                "type": "value",
                "data": count,
                "_SingleValue": True,
                "_SingleNumberValue": True,
                "_SingleIntValue": True,
            }
        else:
            self.value_data = deep_unwrap(deep_wrap(dict(value_data)))

    def _template(self) -> Template:
        result = super()._template()
        result["_FSlash"] = True
        result["data"] = self.count
        result["rule"] = self.rule
        result["rule_data"] = self.rule_data
        result["value_data"] = self.value_data
        return result

    @classmethod
    def try_from(cls, data: Template) -> DataFSlash | None:
        if not data.get("_FSlash", False):
            base = SingleIntValue.try_from(data)
            if base is None:
                return None
            return cls(base.value, "V", None)
        count = cast(int, data["data"])
        return cls(
            count,
            cast(str, data["rule"]),
            cast(str | None, data.get("rule_data")),
            data.get("value_data"),
        )


class RuleFSlash(AbstractClueRule):
    id = "F/"
    name = "FSlash"
    name.zh_CN = "对称抵消"
    doc = (
        "F/:X. For every clue, centered on that cell: if two centrally symmetric "
        "cells are both mines, both count as non-mines for that clue only. "
        "The clue shows X's value under this per-clue transformation."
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
            count = _clue_count(xobj)
            board.set_value(pos, ValueFSlash(
                pos,
                count=count,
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
        count: int = 0,
        rule: str = "V",
        rule_data: str | None = None,
        value_data: Any = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__(pos, *args, **kwargs)
        self.pos = pos
        self.count = count
        self.rule = rule
        self.rule_data = rule_data
        self.value = DataFSlash(count, rule, rule_data, value_data)

    @classmethod
    def from_json(cls, pos: Position, data: JSONObject) -> AbstractValue:
        _data = deep_unwrap(data)
        if not is_value_template(_data):
            raise TypeError("value is not template")
        value = DataFSlash.try_from(cast(Template, _data))
        if value is None:
            raise ValueError("value is empty")
        return cls(pos, value.count, value.rule, value.rule_data, value.value_data)

    def _x_clue(self) -> AbstractClueValue:
        """按保存的 X 规则与原始线索模板重建 X 线索对象。"""
        from minesweepervariants.impl.impl_obj import get_rule, get_value
        rule_id = get_rule(self.rule).id
        clue = get_value(self.pos, rule_id, ImmutableDict(self.value.value_data))
        if not isinstance(clue, AbstractClueValue):
            raise ValueError(f"[F/] 无法重建线索规则 [{self.rule}]")
        return clue

    def high_light(self, board: Board) -> list[Position]:
        temp = board.clone()
        _cancel_symmetric_pairs(temp, self.pos)
        return self._x_clue().high_light(temp)

    def invalid(self, board: Board) -> bool:
        positions = self.high_light(board)
        if not positions:
            return True
        return board.batch(positions, mode="type", special="raw").count("N") == 0

    def create_constraints(self, board: Board, switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        # X 的约束需要作用在"抵消后"的雷变量上，并统一由本线索的开关控制。
        from minesweepervariants.impl.rule.sharpRule.Csharp import FakeSwitch
        proxy = _MirrorBoard(board, self.pos)
        self._x_clue().create_constraints(proxy, FakeSwitch(s))
