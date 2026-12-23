#!/usr/bin/env python3
# -*- coding:utf-8 -*-

"""
[CQ] 王后 (Chess-Queen)：线索表示八方向上雷数总和

作者: NT (2201963934)
最后编辑时间: 2026-12-03 00:47:25
"""

from typing import List, cast

from minesweepervariants.abs.rule import AbstractValue
from minesweepervariants.abs.Rrule import AbstractClueRule, AbstractClueValue
from minesweepervariants.board import Board, Position
from minesweepervariants.impl.summon.solver import Switch
from minesweepervariants.json_object import JSONObject, deep_unwrap
from minesweepervariants.utils.tool import get_logger
from minesweepervariants.utils.value_template import (
    SingleIntValue,
    Template,
    is_value_template,
)


def _queen_positions(board: Board, pos: Position) -> List[Position]:
    """获取与给定位置在王后移动范围内的所有位置（横纵+斜向）。"""
    positions: List[Position] = []
    boundary = board.boundary(pos.board_key)
    max_row, max_col = boundary.row, boundary.col
    row, col = pos.row, pos.col

    # 同列（纵向）
    for r in range(max_row + 1):
        if r == row:
            continue
        other = board.get_pos(r, col, pos.board_key)
        if other is not None:
            positions.append(other)

    # 同行（横向）
    for c in range(max_col + 1):
        if c == col:
            continue
        other = board.get_pos(row, c, pos.board_key)
        if other is not None:
            positions.append(other)

    # 四个斜向
    for dr, dc in ((1, 1), (-1, -1), (-1, 1), (1, -1)):
        r, c = row + dr, col + dc
        while 0 <= r <= max_row and 0 <= c <= max_col:
            other = board.get_pos(r, c, pos.board_key)
            if other is not None:
                positions.append(other)
            r += dr
            c += dc

    return positions


class RuleCQ(AbstractClueRule):
    id = "CQ"
    name = "Chess-Queen"
    name.zh_CN = "王后"
    doc = "Clue indicates the total number of mines in the eight directions"
    doc.zh_CN = "线索表示八方向上雷数总和"
    tags = ["Creative", "Local", "Number Clue", "Construction"]
    creation_time = "2025-08-13"
    author = ("NT", 2201963934)

    def fill(self, board: Board) -> Board:
        logger = get_logger()
        for pos, _ in board("N"):
            queen_positions = _queen_positions(board, pos)
            value = len([
                _pos for _pos in queen_positions
                if board.get_type(_pos) == "F"
            ])
            board.set_value(pos, ValueCQ(pos, count=value))
            logger.debug(f"Set {pos} to CQ[{value}]")
        return board


class ValueCQ(AbstractClueValue):
    id = RuleCQ.id

    def __init__(self, pos: Position, count: int = 0) -> None:
        super().__init__(pos)
        self.value: SingleIntValue = SingleIntValue(count)

    @property
    def count(self) -> int:
        return self.value.value

    def __repr__(self) -> str:
        return str(self.count)

    @classmethod
    def from_json(cls, pos: Position, data: JSONObject) -> AbstractValue:
        _data = deep_unwrap(data)
        if not is_value_template(_data):
            raise TypeError("CQ value is not a template")
        value = SingleIntValue.try_from(cast(Template, _data))
        if value is None:
            raise ValueError("CQ value template is invalid")
        return cls(pos, count=value.value)

    def high_light(self, board: Board) -> List[Position]:
        return _queen_positions(board, self.pos)

    def invalid(self, board: Board) -> bool:
        return board.batch(
            _queen_positions(board, self.pos),
            mode="type",
            special="raw",
        ).count("N") == 0

    def create_constraints(self, board: Board, switch: Switch):
        """创建CP-SAT约束：王后移动范围内格子的雷数等于count"""
        model = board.get_model()
        s = switch.get(model, self)

        queen_positions = _queen_positions(board, self.pos)
        neighbor_vars = []

        for neighbor in queen_positions:
            var = board.get_variable(neighbor)
            if var is not None:
                neighbor_vars.append(var)

        if neighbor_vars:
            model.add(sum(neighbor_vars) == self.count).only_enforce_if(s)


# 向后兼容旧导入：1XStar 仍从本模块引用基类
Rule1XStar = RuleCQ
Value1XStar = ValueCQ
