#!/usr/bin/env python3
# -*- coding:utf-8 -*-
#
# @Time    : 2026-12-03 11:40:03
# @Author  : NT (2201963934)
# @FileName: 2C2.py
"""
[2C2] 双截棍 (Nunchaku)：所有的雷分为棍或链，棍是四联通矩形，链是单格，
链和棍均不挨着其他雷，链组成一条八连通蛇，且两端各连接一个棍。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Tuple

from ortools.sat.python.cp_model import IntVar

from ....abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board, Position
from .connect import connect

if TYPE_CHECKING:
    from minesweepervariants.impl.summon.solver import Switch


class Rule2C2(AbstractMinesRule):
    id = "2C2"
    name = "Nunchaku"
    name.zh_CN = "双截棍"
    doc = (
        "All mines are split into two clubs and one chain. A club is a filled "
        "4-connected rectangle with at least two cells; the chain is a set of "
        "single cells forming one 8-connected snake. The two ends of the chain "
        "each touch a different club diagonally, and neither clubs nor chain "
        "are orthogonally adjacent to any other mine."
    )
    doc.zh_CN = (
        "所有的雷分为棍或链，棍是四联通矩形，链是单格，链和棍均不挨着其他雷，"
        "链组成一条八连通蛇，且两端各连接一个棍。"
    )
    author = ("NT", 2201963934)
    tags = ["Creative", "Global", "Construction", "Connectivity"]
    creation_time = "2026-12-03 11:40:03"

    @staticmethod
    def _le(model, var: IntVar, value: int, name: str, s: IntVar) -> IntVar:
        """返回布尔变量 lit，使 s 为真时 lit 等价于 var <= value。"""
        lit = model.new_bool_var(name)
        model.add(var <= value).only_enforce_if([lit, s])
        model.add(var >= value + 1).only_enforce_if([lit.Not(), s])
        return lit

    @staticmethod
    def _ge(model, var: IntVar, value: int, name: str, s: IntVar) -> IntVar:
        """返回布尔变量 lit，使 s 为真时 lit 等价于 var >= value。"""
        lit = model.new_bool_var(name)
        model.add(var >= value).only_enforce_if([lit, s])
        model.add(var <= value - 1).only_enforce_if([lit.Not(), s])
        return lit

    def _rectangle(
        self,
        model,
        key: str,
        index: int,
        rows: int,
        cols: int,
        positions: List[Position],
        s: IntVar,
    ) -> Tuple[
        IntVar,
        IntVar,
        Dict[int, IntVar],
        Dict[int, IntVar],
        Dict[Position, IntVar],
    ]:
        """用一个包围盒描述一个棍。

        返回 (r_min, c_min, 行是否在盒内, 列是否在盒内, 每格是否属于该棍)。
        """
        r_min = model.new_int_var(0, rows - 1, f"2C2_{key}_rmin_{index}")
        r_max = model.new_int_var(0, rows - 1, f"2C2_{key}_rmax_{index}")
        c_min = model.new_int_var(0, cols - 1, f"2C2_{key}_cmin_{index}")
        c_max = model.new_int_var(0, cols - 1, f"2C2_{key}_cmax_{index}")
        model.add(r_min <= r_max).only_enforce_if(s)
        model.add(c_min <= c_max).only_enforce_if(s)

        # 棍的面积至少为 2，即不能是 1x1；等价于至少一个方向长度 >= 2。
        tall = model.new_bool_var(f"2C2_{key}_tall_{index}")
        model.add(r_max - r_min >= 1).only_enforce_if([tall, s])
        model.add(r_max - r_min <= 0).only_enforce_if([tall.Not(), s])
        wide = model.new_bool_var(f"2C2_{key}_wide_{index}")
        model.add(c_max - c_min >= 1).only_enforce_if([wide, s])
        model.add(c_max - c_min <= 0).only_enforce_if([wide.Not(), s])
        model.add_bool_or([tall, wide]).only_enforce_if(s)

        # row_in[r] / col_in[c] 精确表示该行 / 列是否落在包围盒内。
        row_in: Dict[int, IntVar] = {}
        for r in range(rows):
            at_least_min = self._le(
                model, r_min, r, f"2C2_{key}_rmin_le_{index}_{r}", s
            )
            at_most_max = self._ge(
                model, r_max, r, f"2C2_{key}_rmax_ge_{index}_{r}", s
            )
            inside = model.new_bool_var(f"2C2_{key}_rin_{index}_{r}")
            model.add_min_equality(
                inside, [at_least_min, at_most_max]
            ).only_enforce_if(s)
            row_in[r] = inside

        col_in: Dict[int, IntVar] = {}
        for c in range(cols):
            at_least_min = self._le(
                model, c_min, c, f"2C2_{key}_cmin_le_{index}_{c}", s
            )
            at_most_max = self._ge(
                model, c_max, c, f"2C2_{key}_cmax_ge_{index}_{c}", s
            )
            inside = model.new_bool_var(f"2C2_{key}_cin_{index}_{c}")
            model.add_min_equality(
                inside, [at_least_min, at_most_max]
            ).only_enforce_if(s)
            col_in[c] = inside

        inside_cell: Dict[Position, IntVar] = {}
        for pos in positions:
            cell = model.new_bool_var(
                f"2C2_{key}_club_{index}_{pos.col}_{pos.row}"
            )
            model.add_min_equality(
                cell, [row_in[pos.row], col_in[pos.col]]
            ).only_enforce_if(s)
            inside_cell[pos] = cell
        return r_min, c_min, row_in, col_in, inside_cell

    def create_constraints(self, board: 'Board', switch: 'Switch') -> None:
        model = board.get_model()
        s = switch.get(model, self)

        for key in board.get_interactive_keys():
            bound = board.boundary(key)
            rows = bound.row + 1
            cols = bound.col + 1

            positions: List[Position] = []
            for r in range(rows):
                for c in range(cols):
                    pos = board.get_pos(r, c, key)
                    if pos is not None:
                        positions.append(pos)
            if not positions:
                continue

            mine: Dict[Position, IntVar] = {}
            for pos in positions:
                var = board.get_variable(pos, special='raw')
                if var is not None:
                    mine[pos] = var
            cells = list(mine)
            if not cells:
                continue
            cell_set = set(cells)

            nei4 = {
                p: [q for q in p.neighbors(1) if q in cell_set]
                for p in cells
            }
            nei8 = {
                p: [q for q in p.neighbors(2) if q in cell_set]
                for p in cells
            }

            # 两个棍：各由一个包围盒描述，盒内所有格子都是雷。
            r_min0, c_min0, row_in0, col_in0, club0 = self._rectangle(
                model, key, 0, rows, cols, positions, s
            )
            r_min1, c_min1, row_in1, col_in1, club1 = self._rectangle(
                model, key, 1, rows, cols, positions, s
            )

            # 包围盒不能覆盖没有雷变量的格子。
            for pos in positions:
                if pos not in mine:
                    model.add(club0[pos] == 0).only_enforce_if(s)
                    model.add(club1[pos] == 0).only_enforce_if(s)
            # 掩码等无效坐标没有 Position，单独禁止包围盒覆盖它们。
            for r in range(rows):
                for c in range(cols):
                    if board.get_pos(r, c, key) is None:
                        model.add(row_in0[r] + col_in0[c] <= 1).only_enforce_if(s)
                        model.add(row_in1[r] + col_in1[c] <= 1).only_enforce_if(s)

            # 两个棍互不重叠；剩余雷全部属于链。
            chain: Dict[Position, IntVar] = {}
            for pos in cells:
                model.add(club0[pos] + club1[pos] <= 1).only_enforce_if(s)
                chain[pos] = model.new_bool_var(
                    f"2C2_{key}_chain_{pos.col}_{pos.row}"
                )
                model.add(
                    mine[pos] == club0[pos] + club1[pos] + chain[pos]
                ).only_enforce_if(s)

            # 两个棍之间不能八连通接触（对角也不行）。
            for pos in cells:
                for other in nei8[pos]:
                    model.add(
                        club0[pos] + club1[other] <= 1
                    ).only_enforce_if(s)
                    model.add(
                        club1[pos] + club0[other] <= 1
                    ).only_enforce_if(s)

            # 链是单格：链格不能与任何雷四连通相邻。
            for pos in cells:
                for other in nei4[pos]:
                    model.add(
                        chain[pos] + mine[other] <= 1
                    ).only_enforce_if(s)

            # 避免两个棍的包围盒标签互换造成的对称解。
            model.add(
                r_min0 * cols + c_min0 <= r_min1 * cols + c_min1
            ).only_enforce_if(s)

            # 链的度数：每个链格恰有 1 或 2 个八连通链邻居。
            endpoint: Dict[Position, IntVar] = {}
            for pos in cells:
                degree = sum(chain[other] for other in nei8[pos])
                model.add(degree >= 1).only_enforce_if([chain[pos], s])
                model.add(degree <= 2).only_enforce_if([chain[pos], s])
                ep = model.new_bool_var(
                    f"2C2_{key}_endpoint_{pos.col}_{pos.row}"
                )
                endpoint[pos] = ep
                model.add(ep <= chain[pos]).only_enforce_if(s)
                # 链格度数为 1 时是端点；度数为 2 时不是端点。
                model.add(ep + degree >= 2).only_enforce_if([chain[pos], s])
                model.add(ep + degree <= 2).only_enforce_if([chain[pos], s])

            # 蛇恰好有两个端点。
            model.add(sum(endpoint.values()) == 2).only_enforce_if(s)

            # 所有链格八连通成一条蛇。
            connect(
                model=model,
                board=board,
                switch=s,
                component_num=1,
                connect_value=1,
                nei_value=2,
                positions_vars=[(p, chain[p]) for p in cells],
            )

            # 每个端点恰连接一个棍，每个棍恰连接一个端点。
            touch_by_cell: Dict[Position, List[IntVar]] = {
                pos: [] for pos in cells
            }
            for index, club in enumerate((club0, club1)):
                touching: Dict[Position, IntVar] = {}
                for pos in cells:
                    neighbors = nei8[pos]
                    if neighbors:
                        adj = model.new_bool_var(
                            f"2C2_{key}_adj_{index}_{pos.col}_{pos.row}"
                        )
                        model.add_max_equality(
                            adj, [club[other] for other in neighbors]
                        ).only_enforce_if(s)
                    else:
                        adj = model.new_bool_var(
                            f"2C2_{key}_adj_{index}_{pos.col}_{pos.row}"
                        )
                        model.add(adj == 0).only_enforce_if(s)

                    touch = model.new_bool_var(
                        f"2C2_{key}_touch_{index}_{pos.col}_{pos.row}"
                    )
                    touching[pos] = touch
                    touch_by_cell[pos].append(touch)
                    model.add(touch <= endpoint[pos]).only_enforce_if(s)
                    model.add(touch <= adj).only_enforce_if(s)
                    model.add(
                        touch >= endpoint[pos] + adj - 1
                    ).only_enforce_if(s)

                    # 内部链格不能八连通接触任何棍格。
                    model.add(
                        chain[pos] - endpoint[pos] + adj <= 1
                    ).only_enforce_if(s)

                model.add(sum(touching.values()) == 1).only_enforce_if(s)

            for pos in cells:
                model.add(
                    sum(touch_by_cell[pos]) == endpoint[pos]
                ).only_enforce_if(s)
