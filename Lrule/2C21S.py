#!/usr/bin/env python3
# -*- coding:utf-8 -*-
#
# @Time    : 2026-12-03 17:27:04
# @Author  : NT (2201963934)
# @FileName: 2C21S.py
"""
[2C21S] 对角双蛇 (Diagonal Double Snake)：所有的雷组成 0~2 条对角连通的蛇。
如果存在 2 条蛇，则它们位于不同的奇偶性；不同奇偶性的蛇可以相邻。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Tuple

from ortools.sat.python.cp_model import IntVar

from ....abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board, Position
from .connect import connect

if TYPE_CHECKING:
    from minesweepervariants.impl.summon.solver import Switch


class Rule2C21S(AbstractMinesRule):
    id = "2C21S"
    name = "Diagonal Double Snake"
    name.zh_CN = "对角双蛇"
    doc = (
        "All mines form 0 to 2 diagonally connected snakes. If there are 2 "
        "snakes, they have different parities, and snakes of different "
        "parities may be adjacent."
    )
    doc.zh_CN = (
        "所有的雷组成0~2条对角连通的蛇（如果是2条则两个蛇在不同的奇偶性，"
        "并且不同奇偶性的蛇可以相邻）"
    )
    author = ("NT", 2201963934)
    tags = ["Creative", "Global", "Construction", "Connectivity"]
    creation_time = "2026-12-03 17:27:04"

    def create_constraints(self, board: Board, switch: Switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        for key in board.get_interactive_keys():
            positions_vars: List[Tuple[Position, IntVar]] = [
                (pos, var)
                for pos, var in board("always", mode="variable", key=key)
            ]
            if not positions_vars:
                continue

            def diagonal_neighbors(pos: Position) -> List[Position]:
                # 对角相邻：欧几里得距离平方恰好为 2，即 (row±1, col±1)。
                return [
                    other
                    for other in pos.neighbors(2, 2)
                    if board.is_valid(other)
                ]

            # 所有雷按“对角相邻”连通；每个连通块就是一条蛇。
            root_vars = [
                model.new_bool_var(
                    f"2C21S_{key}_root_{pos.col}_{pos.row}"
                )
                for pos, _ in positions_vars
            ]
            component_ids = connect(
                model=model,
                board=board,
                switch=s,
                component_num=None,
                connect_value=1,
                nei_value=diagonal_neighbors,
                root_vars=root_vars,
                positions_vars=positions_vars,
            )
            # 非雷格不属于任何连通块；固定其分量编号以避免无意义的搜索空间。
            for index, (_, var) in enumerate(positions_vars):
                model.add(component_ids[index] == 0).only_enforce_if(
                    [var.Not(), s]
                )

            endpoint_vars: List[IntVar] = []
            for pos, var in positions_vars:
                neighbors = diagonal_neighbors(pos)
                degree = model.new_int_var(
                    0,
                    len(neighbors),
                    f"2C21S_{key}_degree_{pos.col}_{pos.row}",
                )
                model.add(
                    degree
                    == sum(
                        board.get_variable(other, special="raw")
                        for other in neighbors
                    )
                )

                # 蛇是宽度为 1 的路径：每个雷格有 1 或 2 个对角雷邻居。
                # 这也排除了单格雷（长度 1 的退化蛇）。
                model.add(degree >= 1).only_enforce_if([var, s])
                model.add(degree <= 2).only_enforce_if([var, s])

                endpoint = model.new_bool_var(
                    f"2C21S_{key}_endpoint_{pos.col}_{pos.row}"
                )
                endpoint_vars.append(endpoint)
                model.add(degree == 1).only_enforce_if([endpoint, s])
                model.add(var == 1).only_enforce_if([endpoint, s])

            # 每个连通块是一条路径，因此恰好有 2 个端点；
            # 环没有端点，会被这个等式排除。
            model.add(
                sum(endpoint_vars) == 2 * sum(root_vars)
            ).only_enforce_if(s)

            # 对角相邻保持棋盘奇偶性，所以每条蛇的奇偶性由根格决定。
            # 每种奇偶性至多一条蛇：0~2 条蛇，且两条蛇奇偶性不同。
            even_roots = [
                root
                for root, (pos, _) in zip(root_vars, positions_vars)
                if (pos.row + pos.col) % 2 == 0
            ]
            odd_roots = [
                root
                for root, (pos, _) in zip(root_vars, positions_vars)
                if (pos.row + pos.col) % 2 == 1
            ]
            model.add(sum(even_roots) <= 1).only_enforce_if(s)
            model.add(sum(odd_roots) <= 1).only_enforce_if(s)
