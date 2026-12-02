#!/usr/bin/env python3
# -*- coding:utf-8 -*-

"""
[1K'] 骑士' (Knight')：线索表示马步范围内未被邻格雷遮挡的雷数
"""

from minesweepervariants.abs.Rrule import AbstractClueRule, AbstractClueValue
from minesweepervariants.abs.rule import AbstractValue
from minesweepervariants.board import Board, Position
from minesweepervariants.impl.summon.solver import Switch
from minesweepervariants.json_object import JSONObject, deep_unwrap
from minesweepervariants.utils.value_template import SingleIntValue, is_value_template


# 8 个马步偏移：(dr, dc, blocker_dr, blocker_dc)
# blocker 是对应方向上的正交邻格；若该邻格为雷，则此马步格不计数
_KNIGHT_OFFSETS = (
    (-2, -1, -1, 0),  # 上偏左，受上邻格影响
    (-2, 1, -1, 0),   # 上偏右，受上邻格影响
    (-1, -2, 0, -1),  # 左偏上，受左邻格影响
    (1, -2, 0, -1),   # 左偏下，受左邻格影响
    (1, 2, 0, 1),     # 右偏下，受右邻格影响
    (-1, 2, 0, 1),    # 右偏上，受右邻格影响
    (2, -1, 1, 0),    # 下偏左，受下邻格影响
    (2, 1, 1, 0),     # 下偏右，受下邻格影响
)


def _knight_cells(pos: Position, board: Board):
    """返回 (马步格, 阻挡邻格) 列表，仅保留马步格在界内的项。"""
    result = []
    for dr, dc, bdr, bdc in _KNIGHT_OFFSETS:
        kpos = board.get_pos(pos.row + dr, pos.col + dc, pos.board_key)
        if kpos is None or not board.in_bounds(kpos):
            continue
        bpos = board.get_pos(pos.row + bdr, pos.col + bdc, pos.board_key)
        result.append((kpos, bpos))
    return result


class Rule1KPrime(AbstractClueRule):
    id = "1K'"
    name = "Knight'"
    name.zh_CN = "骑士'"  # type: ignore[attr-defined]
    doc = (
        "Clue indicates the number of mines in the knight's move range. "
        "If an orthogonally adjacent cell of the clue is a mine, the two knight-step "
        "cells in that direction are not counted. For example, if the right adjacent "
        "cell is a mine, the upper-right and lower-right knight-step cells are not counted."
    )
    doc.zh_CN = (  # type: ignore[attr-defined]
        "线索是1K范围，如果一个线索的某个邻格有雷，则该方向上的两个马步格的雷不算。"
        "例如一个线索的右邻格是雷，则右偏上和右偏下两格的雷不算。"
    )
    tags = ["Original", "Local", "Number Clue"]
    creation_time = "2026-04-17"
    author = ("未知", 2947571390)

    def fill(self, board: Board) -> Board:
        for pos, _ in board("N", special="raw"):
            count = 0
            for kpos, bpos in _knight_cells(pos, board):
                if board.get_type(kpos, special="raw") != "F":
                    continue
                if bpos is not None and board.in_bounds(bpos) and board.get_type(bpos, special="raw") == "F":
                    continue
                count += 1
            board.set_value(pos, Value1KPrime(pos, count=count))
        return board


class Value1KPrime(AbstractClueValue):
    id = Rule1KPrime.id

    def __init__(self, pos: Position, count: int = 0):
        super().__init__(pos)
        self.count = count
        self.value = SingleIntValue(self.count)

    @classmethod
    def from_json(cls, pos: Position, data: JSONObject) -> AbstractValue:
        _data = deep_unwrap(data)

        if not is_value_template(_data):
            raise TypeError()

        value = SingleIntValue.try_from(_data)
        if value is None:
            raise ValueError()

        return cls(pos, count=value.value)

    def high_light(self, board: Board) -> list[Position]:
        positions = []
        seen = set()
        for kpos, bpos in _knight_cells(self.pos, board):
            for p in (kpos, bpos):
                if p is not None and board.in_bounds(p) and p not in seen:
                    seen.add(p)
                    positions.append(p)
        return positions

    def create_constraints(self, board: Board, switch: Switch):
        model = board.get_model()
        s = switch.get(model, self.pos)

        terms = []
        for idx, (kpos, bpos) in enumerate(_knight_cells(self.pos, board)):
            kvar = board.get_variable(kpos)
            if kvar is None:
                continue

            bvar = None
            if bpos is not None and board.in_bounds(bpos):
                bvar = board.get_variable(bpos)

            if bvar is None:
                terms.append(kvar)
                continue

            c = model.new_bool_var(f"1kp_{self.pos}_{idx}")
            model.add_bool_and([kvar, bvar.Not()]).only_enforce_if(c)
            model.add_bool_or([kvar.Not(), bvar]).only_enforce_if(c.Not())
            terms.append(c)

        if terms:
            model.add(sum(terms) == self.count).only_enforce_if(s)
        else:
            model.add(self.count == 0).only_enforce_if(s)
