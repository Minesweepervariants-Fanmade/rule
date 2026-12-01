#!/usr/bin/env python3
# -*- coding:utf-8 -*-

"""
[1E'] 视差 (Eyesight')：线索表示纵向和横向的视野之差，箭头指示视野更长的方向。

每条线索分别向上下左右四个方向观察，直到遇到雷或边界为止；
横向视野为左右两侧可见非雷格数之和，纵向视野为上下两侧可见非雷格数之和。
线索值为 纵向视野 - 横向视野：正值表示纵向视野更长（箭头上下），
负值表示横向视野更长（箭头左右），零表示二者相等。
"""
from typing import Dict, cast

from minesweepervariants.abs.rule import AbstractValue
from minesweepervariants.board import Board, Position, JSONObject
from minesweepervariants.json_object import deep_unwrap
from minesweepervariants.utils.value_template import (
    SingleIntValue,
    Template,
    is_value_template,
)
from minesweepervariants.utils.web_template import Number, StrWithArrow
from ....abs.Rrule import AbstractClueRule, AbstractClueValue
from ....utils.image_template import get_image, get_text, get_row, get_col, get_dummy

# (列偏移, 行偏移)
_RIGHT = (1, 0)
_LEFT = (-1, 0)
_DOWN = (0, 1)
_UP = (0, -1)
_DIRECTIONS = (_RIGHT, _LEFT, _DOWN, _UP)


def _line_to_boundary(
    board: 'Board', pos: 'Position', direction: tuple[int, int]
) -> list[tuple['Position', object]]:
    """返回从 pos 出发、沿 direction 到边界（或遮罩）为止的所有格及其雷变量。"""
    d_col, d_row = direction
    result: list[tuple['Position', object]] = []
    n = 1
    while True:
        cur = pos.shift(d_col * n, d_row * n)
        if not board.in_bounds(cur):
            break
        var = board.get_variable(cur)
        if var is None:
            break
        result.append((cur, var))
        n += 1
    return result


def _visible_count(board: 'Board', pos: 'Position', direction: tuple[int, int]) -> int:
    """返回从 pos 出发沿 direction 能看到的连续非雷格数量（不含自身）。"""
    d_col, d_row = direction
    n = 1
    while True:
        cur = pos.shift(d_col * n, d_row * n)
        if not board.in_bounds(cur):
            break
        if board.get_type(cur) == "F":
            break
        n += 1
    return n - 1


class Rule1E(AbstractClueRule):
    id = "1E'"
    aliases = ("E'",)
    name = "Eyesight'"
    name.zh_CN = "视差"
    doc = (
        "Clue shows the difference between vertical and horizontal eyesight, "
        "with an arrow indicating the direction with longer sight"
    )
    doc.zh_CN = "线索表示纵向和横向的视野之差，箭头指示视野更长的方向"
    tags = ["Local", "Number Clue", "Arrow Clue", "Extensive Trial", "Creative"]
    creation_time = "2025-08-06"
    author = ("", 0)

    def fill(self, board: 'Board') -> 'Board':
        for pos, _ in board("N"):
            horizontal = (
                _visible_count(board, pos, _RIGHT)
                + _visible_count(board, pos, _LEFT)
            )
            vertical = (
                _visible_count(board, pos, _UP)
                + _visible_count(board, pos, _DOWN)
            )
            board.set_value(pos, Value1E(pos, vertical - horizontal))
        return board


class Value1E(AbstractClueValue):
    id = Rule1E.id

    def __init__(
        self, pos: 'Position', value: int, *args: object, **kwargs: object
    ) -> None:
        super().__init__(pos, *args, **kwargs)
        self.pos = pos
        self.value: SingleIntValue = SingleIntValue(value)

    @classmethod
    def from_json(cls, pos: 'Position', data: 'JSONObject') -> 'AbstractValue':
        _data = deep_unwrap(data)

        if not is_value_template(_data):
            raise TypeError("value is not template")

        value = SingleIntValue.try_from(cast(Template, _data))
        if value is None:
            raise ValueError("value is empty")

        return cls(pos, value.value)

    def __repr__(self) -> str:
        return str(self.value.value)

    def high_light(self, board: 'Board') -> list['Position']:
        positions: list['Position'] = []
        for direction in _DIRECTIONS:
            d_col, d_row = direction
            n = 0
            while True:
                cur = self.pos.shift(d_col * n, d_row * n)
                if not board.in_bounds(cur):
                    break
                if board.get_type(cur, special="raw") == "F":
                    break
                positions.append(cur)
                n += 1
        return positions

    def create_constraints(self, board: 'Board', switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        # 每条方向线上，e_i 表示“第一个雷出现在第 i 格”（0-based），
        # e_len 表示“该方向上没有雷”。可见数量恰好等于这个下标。
        terms = []
        for direction, sign in (
            (_RIGHT, -1),
            (_LEFT, -1),
            (_DOWN, 1),
            (_UP, 1),
        ):
            line = _line_to_boundary(board, self.pos, direction)
            d_col, d_row = direction
            flags = []

            for index, (_, var) in enumerate(line):
                first_mine = model.new_bool_var(
                    f"1E'_{self.pos.col}_{self.pos.row}_"
                    f"{d_col}_{d_row}_first_{index}"
                )
                model.add(var == 1).only_enforce_if([first_mine, s])
                for _, before_var in line[:index]:
                    model.add(before_var == 0).only_enforce_if([first_mine, s])
                flags.append(first_mine)
                terms.append(sign * index * first_mine)

            no_mine = model.new_bool_var(
                f"1E'_{self.pos.col}_{self.pos.row}_{d_col}_{d_row}_no_mine"
            )
            for _, var in line:
                model.add(var == 0).only_enforce_if([no_mine, s])
            flags.append(no_mine)
            terms.append(sign * len(line) * no_mine)

            # 至少有一个“第一个雷位置 / 无雷”成立；其余位置会与它冲突。
            model.add_bool_or(flags).only_enforce_if(s)

        model.add(sum(terms) == self.value.value).only_enforce_if(s)

    def web_component(self, board) -> Dict:
        value = self.value.value
        if value == 0:
            return Number(0)
        if value > 0:
            return StrWithArrow(str(value), "up_down")
        return StrWithArrow(str(-value), "left_right")

    def compose(self, board):
        value = self.value.value
        if value == 0:
            return super().compose(board)
        if value > 0:
            return get_row(
                get_dummy(width=0.15),
                get_image("double_vertical_arrow"),
                get_dummy(width=-0.15),
                get_text(str(value)),
                get_dummy(width=0.15),
            )
        return get_col(
            get_image(
                "double_horizontal_arrow",
                image_height=0.4,
            ),
            get_dummy(height=-0.1),
            get_text(str(-value)),
        )
