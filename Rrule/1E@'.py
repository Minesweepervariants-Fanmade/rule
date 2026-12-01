#!/usr/bin/env python3
# -*- coding:utf-8 -*-

"""
[1E@'] 完整视野：视野范围与 1E@ 相同，但只计数能完整看到的格子（包括自己）。
"""
import math
from fractions import Fraction
from functools import cache
from typing import List, Optional, cast

from minesweepervariants.abs.rule import AbstractValue
from minesweepervariants.board import Board, MASTER_BOARD_KEY, Position, Size
from minesweepervariants.json_object import JSONObject, deep_unwrap
from minesweepervariants.utils.impl_obj import MINES_TAG
from minesweepervariants.utils.value_template import (
    SingleIntValue,
    Template,
    is_value_template,
)

from ....abs.Rrule import AbstractClueRule, AbstractClueValue


class GridPoint:
    """射线与网格交点使用的精确坐标点。"""

    __slots__ = ("x", "y")

    def __init__(self, x: float | int | Fraction, y: float | int | Fraction):
        self.x = Fraction(x)
        self.y = Fraction(y)

    def __hash__(self):
        return hash((self.x, self.y))

    def __eq__(self, other):
        if not isinstance(other, GridPoint):
            return False
        return self.x == other.x and self.y == other.y

    def __iter__(self):
        yield self.x
        yield self.y

    def __repr__(self):
        return f"({self.x},{self.y})"


def link_pos2grid_point(
    board: Board,
    pos: Position,
    point: GridPoint,
) -> Optional[GridPoint]:
    """沿 pos 中心到 point 的射线找第一个落点；落点在 point 之前则返回 None。"""
    start_x = Fraction(pos.row) + Fraction(1, 2)
    start_y = Fraction(pos.col) + Fraction(1, 2)
    target_x = int(point.x)
    target_y = int(point.y)

    line_y_k = Fraction(target_x - start_x, target_y - start_y)
    line_y_b = start_x - line_y_k * start_y
    line_x_k = Fraction(target_y - start_y, target_x - start_x)
    line_x_b = start_y - line_x_k * start_x

    check_start_x = start_x
    check_end_x = int(start_x) + (1 if start_x < target_x else 0)

    check_y = start_y
    check_x = start_x

    while True:
        check_start_y = line_x_k * check_start_x + line_x_b
        check_end_y = line_x_k * check_end_x + line_x_b
        if start_y > target_y:
            check_start_y = math.ceil(check_start_y) - 1
            check_end_y = math.floor(check_end_y) - 1
        else:
            check_start_y = math.floor(check_start_y)
            check_end_y = math.ceil(check_end_y)

        if check_start_x < check_end_x:
            check_pos_x = int(check_start_x)
        else:
            check_pos_x = int(check_end_x)
        flag = False
        for check_pos_y in range(
            check_start_y, check_end_y,
            1 if check_start_y < check_end_y else -1,
        ):
            if check_pos_y >= 0 and check_pos_x >= 0:
                check_pos = board.get_pos(check_pos_x, check_pos_y)
                if check_pos and board.get_type(check_pos) in "NC":
                    continue
            if check_pos_y == check_start_y:
                check_x = check_start_x
                check_y = line_x_k * check_start_x + line_x_b
            else:
                check_x = line_y_k * (check_pos_y + (check_start_y > check_end_y)) + line_y_b
                check_y = check_pos_y + (check_start_y > check_end_y)
            flag = True
            break

        if flag:
            break

        check_start_x = check_end_x
        check_end_x = check_end_x + (1 if start_x < target_x else -1)

    if min(float(start_y), target_y) < check_y < max(float(start_y), target_y):
        return None

    return GridPoint(check_x, check_y)


def _master_shadow(board: Board, board_key: str, rows: int, cols: int) -> Board:
    """把指定题板的雷布局复制到一张主板上，供只认主板的射线工具使用。"""
    shadow = Board()
    shadow.generate_board(MASTER_BOARD_KEY, Size(cols, rows))
    for row in range(rows):
        for col in range(cols):
            src = board.get_pos(row, col, board_key)
            dst = shadow.get_pos(row, col, MASTER_BOARD_KEY)
            if src is None or dst is None:
                continue
            shadow.set_value(dst, MINES_TAG if board.get_type(src) == "F" else None)
    return shadow


def _corner_points(row: int, col: int):
    return (
        (row, col),
        (row + 1, col),
        (row, col + 1),
        (row + 1, col + 1),
    )


def _fully_visible_positions(board: Board, pos: Position) -> List[Position]:
    """返回当前答案中从 pos 出发能被完整看到的格子。"""
    board_key = pos.board_key
    size = board.get_config(board_key, "size")
    rows, cols = size.rows, size.cols
    shadow = _master_shadow(board, board_key, rows, cols)
    origin = shadow.get_pos(pos.row, pos.col, MASTER_BOARD_KEY)
    if origin is None:
        return []

    result: List[Position] = []
    for row in range(rows):
        for col in range(cols):
            target = board.get_pos(row, col, board_key)
            if target is None or board.get_type(target) == "F":
                continue
            if all(
                link_pos2grid_point(shadow, origin, GridPoint(gr, gc)) is not None
                for gr, gc in _corner_points(row, col)
            ):
                result.append(target)
    return result


@cache
def _ray_blockers(
    rows: int,
    cols: int,
    clue_row: int,
    clue_col: int,
    point_row: int,
    point_col: int,
) -> frozenset[tuple[int, int]]:
    """返回会让 clue 到格点的射线提前落下的格子坐标。

    射线工具在只有一个格子为雷时返回落点；若落点位于目标格点之前则返回 None。
    由于加雷只会缩短视野，射线可见当且仅当这些格子都不是雷。
    """
    board = Board()
    board.generate_board(MASTER_BOARD_KEY, Size(cols, rows))
    origin = board.get_pos(clue_row, clue_col, MASTER_BOARD_KEY)
    point = GridPoint(point_row, point_col)
    if origin is None:
        return frozenset()

    blockers: set[tuple[int, int]] = set()
    for row in range(rows):
        for col in range(cols):
            cell = board.get_pos(row, col, MASTER_BOARD_KEY)
            if cell is None:
                continue
            board.set_value(cell, MINES_TAG)
            if link_pos2grid_point(board, origin, point) is None:
                blockers.add((row, col))
            board.set_value(cell, None)
    return frozenset(blockers)


class Rule1EAtQuote(AbstractClueRule):
    id = "1E@'"
    name = "Full Eyesight@"
    name.zh_CN = "完整视野"  # pyright: ignore[reportAttributeAccessIssue]
    doc = (
        "The clue shows how many cells are fully visible from it, including itself; "
        "the sight range is the same as 1E@ and mines block the sight"
    )
    doc.zh_CN = "完整视野：视野范围与1E@相同，但只计数能完整看到的格子（包括自己）"
    tags = ["Variant", "Local", "Number Clue"]
    creation_time = "2026-11-30 03:20:24"
    author = ("未知", 740652480)

    def fill(self, board: Board) -> Board:
        for key in board.get_interactive_keys():
            for pos, _ in board("N", key=key):
                board[pos] = self.get_obj(board, pos)
        return board

    def get_obj(self, board: Board, pos: Position) -> AbstractClueValue:
        return Value1EAtQuote(pos, len(_fully_visible_positions(board, pos)))


class Value1EAtQuote(AbstractClueValue):
    id = Rule1EAtQuote.id

    def __init__(self, pos: Position, value: int) -> None:
        super().__init__(pos)
        self.value: SingleIntValue = SingleIntValue(value)

    @classmethod
    def type(cls) -> bytes:
        return Rule1EAtQuote.id.encode("utf-8")

    @classmethod
    def from_json(cls, pos: Position, data: JSONObject) -> AbstractValue:
        _data = deep_unwrap(data)
        if not is_value_template(_data):
            raise TypeError("value is not template")
        value = SingleIntValue.try_from(cast(Template, _data))
        if value is None:
            raise ValueError("value is empty")
        return cls(pos, value.value)

    def compose(self, board: Board):
        return self.value.compose()

    def web_component(self, board: Board):
        return self.value.web_component()

    def high_light(self, board: Board) -> List[Position]:
        return _fully_visible_positions(board, self.pos)

    def create_constraints(self, board: Board, switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        board_key = self.pos.board_key
        size = board.get_config(board_key, "size")
        rows, cols = size.rows, size.cols
        terms = []

        for row in range(rows):
            for col in range(cols):
                target = board.get_pos(row, col, board_key)
                if target is None:
                    continue
                target_var = board.get_variable(target)

                blockers: set[tuple[int, int]] = set()
                for point_row, point_col in _corner_points(row, col):
                    blockers.update(
                        _ray_blockers(
                            rows, cols,
                            self.pos.row, self.pos.col,
                            point_row, point_col,
                        )
                    )

                mine_vars = [
                    board.get_variable(board.get_pos(br, bc, board_key))
                    for br, bc in sorted(blockers)
                ]
                mine_vars = [var for var in mine_vars if var is not None]

                full_var = model.new_bool_var(
                    f"1E@'_full_{board_key}_{self.pos.row}_{self.pos.col}_{row}_{col}"
                )
                clear_literals = [target_var.Not()] + [var.Not() for var in mine_vars]
                model.add_bool_and(clear_literals).only_enforce_if(full_var)
                model.add(full_var == 1).only_enforce_if(clear_literals)
                terms.append(full_var)

        model.add(sum(terms) == self.value.value).only_enforce_if(s)
