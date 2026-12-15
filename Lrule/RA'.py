#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[RA'] 图书管理员：图书馆，但是所有雷的雷值被打乱了，你需要自己还原。

语义（与 [RA] 图书馆一致，只是雷值被打乱）：
- 先按 [RA] 图书馆的规则，为每颗雷确定它“本应”拥有的雷值
  （该行内从最左一颗雷开始 1, 2, 3, ...）。
- 然后把这些雷值在**所有雷之间整体打乱**：打乱后所有雷值的可重集合不变，
  但每颗雷拿到的值不再与它所在行/位置对应。
  例如原本三行雷值为 ``123 / 1 / 1234``，打乱后可以是 ``311 / 2 / 4123``。
- 非雷格雷值为 0。

实现说明：
- ``onboard_init``：基于雷的位置计算图书馆雷值可重集合，并用由雷布局确定的
  随机种子整体重排，得到每颗雷显示的打乱雷值（同一雷布局结果稳定）。
- ``create_constraints``：对每个雷值 v，令 ``b(row, v)`` 表示“该行雷数 >= v”，
  则全板雷值等于 v 的雷数必须恰好等于满足 ``b(row, v)`` 的行数；
  这正好等价于“所有雷值的可重集合与图书馆雷值的可重集合相同”。
"""

from __future__ import annotations

import random
from functools import lru_cache
from typing import Dict, List, Tuple, TYPE_CHECKING

from ....abs.Lrule import AbstractMinesRule

if TYPE_CHECKING:
    from minesweepervariants.board import Board, Position
    from ....impl.summon.solver import Switch

NAME = "RA'"

MineKey = Tuple[str, int, int]


def _mines_signature(board: "Board") -> Tuple[MineKey, ...]:
    """返回所有雷格的 (board_key, row, col)，按字典序排序。"""
    result: List[MineKey] = []
    for key in board.get_interactive_keys():
        for pos, t in board(mode="type", key=key, special="raw"):
            if t == "F":
                result.append((key, pos.row, pos.col))
    result.sort()
    return tuple(result)


@lru_cache(maxsize=256)
def _scrambled_map(sig: Tuple[MineKey, ...]) -> Dict[MineKey, int]:
    """给定雷布局，返回每颗雷被打乱后的雷值。

    打乱只改变雷值的归属，保留“图书馆雷值”的可重集合。
    """
    if not sig:
        return {}

    # 图书馆原值：同一行中，从最左到当前格（含）的雷数。
    row_count: Dict[Tuple[str, int], int] = {}
    values: List[int] = []
    for key, row, _col in sig:  # sig 已按 key,row,col 排序
        row_count[(key, row)] = row_count.get((key, row), 0) + 1
        values.append(row_count[(key, row)])

    random.Random("RA'|" + repr(sig)).shuffle(values)
    return {mine: value for mine, value in zip(sig, values)}


class RuleRAp(AbstractMinesRule):
    """[RA'] 图书管理员"""

    id = "RA'"
    name = "LibraryPrime"
    name.zh_CN = "图书管理员"
    doc = "Library with scrambled mine-values; the multiset of mine values is preserved"
    doc.zh_CN = "图书管理员：图书馆，但是所有雷的雷值被打乱了，你需要自己还原。"
    tags = ["Creative", "Local", "Mine-Value"]
    creation_time = "2026-05-24"
    lib_only = True
    author = ("NT", 2201963934)

    def __init__(self, board: "Board" = None, data=None) -> None:
        super().__init__(board, data)
        self.rule = data or "raw"
        self.onboard_init(board)

    @staticmethod
    def _is_mine(board: "Board", pos: "Position") -> bool:
        return board.get_type(pos, special="raw") == "F"

    def onboard_init(self, board: "Board"):
        if board is None:
            return

        def get_type(board: "Board", pos: "Position", *args, **kwargs):
            if not self._is_mine(board, pos):
                return 0
            sig = _mines_signature(board)
            return _scrambled_map(sig).get((pos.board_key, pos.row, pos.col), 0)

        board.register_type_special(NAME, get_type)

    def create_constraints(self, board: "Board", switch: "Switch") -> None:
        model = board.get_model()
        s = switch.get(model, self)

        rows: List[Tuple[str, int, List[object], List[object], int]] = []
        max_len = 0

        for key in board.get_interactive_keys():
            by_row: Dict[int, List["Position"]] = {}
            for pos, _ in board(key=key):
                by_row.setdefault(pos.row, []).append(pos)

            for row, positions in by_row.items():
                positions.sort(key=lambda p: p.col)
                length = len(positions)
                if length == 0:
                    continue
                max_len = max(max_len, length)
                mines = [board.get_variable(p, special="raw") for p in positions]
                dets = [board.get_variable(p, special=NAME) for p in positions]
                rows.append((key, row, mines, dets, length))

        if max_len == 0:
            return

        all_dets: List[object] = []
        for _key, _row, mines, dets, _length in rows:
            for mine, det in zip(mines, dets):
                # 非雷雷值为 0；雷的雷值落在 1..全板最大行长度 内。
                model.add(det == 0).only_enforce_if(mine.Not())
                model.add(det >= 1).only_enforce_if(mine)
                model.add(det <= max_len).only_enforce_if(mine)
            all_dets.extend(dets)

        # 每行雷数 k，以及 b(row, v) <=> (k >= v)。
        row_flags: List[Dict[int, object]] = []
        for key, row, mines, _dets, length in rows:
            k_var = model.new_int_var(0, length, f"RAp_k_{key}_{row}")
            model.add(k_var == sum(mines))

            flags: Dict[int, object] = {}
            for v in range(1, length + 1):
                b = model.new_bool_var(f"RAp_row_{key}_{row}_{v}")
                model.add(k_var >= v).only_enforce_if(b)
                model.add(k_var <= v - 1).only_enforce_if(b.Not())
                flags[v] = b
            row_flags.append(flags)

        # 全板雷值等于 v 的雷数 == 满足“该行雷数 >= v”的行数。
        for v in range(1, max_len + 1):
            eqs: List[object] = []
            for i, det in enumerate(all_dets):
                eq = model.new_bool_var(f"RAp_eq_{i}_{v}")
                model.add(det == v).only_enforce_if(eq)
                model.add(det != v).only_enforce_if(eq.Not())
                eqs.append(eq)

            target = sum(flags[v] for flags in row_flags if v in flags)
            model.add(sum(eqs) == target).only_enforce_if(s)

    def get_deps(self) -> List[str]:
        if self.rule == 'raw':
            return []
        return [self.rule]
