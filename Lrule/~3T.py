#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[~3T] 必三连：所有雷必须在一个等距分布的三雷组中
"""

from itertools import combinations
from typing import Dict, List

from minesweepervariants.abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board
from minesweepervariants.position import Position


class RuleTilde3T(AbstractMinesRule):
    id = "~3T"
    name = "Must-Triple"
    name.zh_CN = "必三连"
    doc = "All mines must belong to an equally spaced group of three mines"
    doc.zh_CN = "必三连：所有雷必须在一个等距分布的三雷组中"
    author = ("タナトス", 280262810)
    tags = ["Variant", "Global", "Construction"]
    creation_time = "2026-12-23 20:32:42"

    def create_constraints(self, board: Board, switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        triple_counter = 0
        for key in board.get_interactive_keys():
            positions: List[Position] = []
            var_by_pos: Dict[Position, object] = {}
            for pos, var in board(key=key, mode="variable"):
                if var is not None and board.is_valid(pos):
                    positions.append(pos)
                    var_by_pos[pos] = var

            if len(positions) < 3:
                for pos in positions:
                    model.add(var_by_pos[pos] == 0).only_enforce_if(s)
                continue

            pos_set = set(positions)
            coverage: Dict[Position, List] = {pos: [] for pos in positions}

            # Enumerate all triples (p1, mid, p2) with mid the exact midpoint
            # of p1 and p2. Each equally spaced collinear triple has a unique
            # pair of endpoints, so no triple is generated twice.
            for p1, p2 in combinations(positions, 2):
                if (p1.col + p2.col) % 2 != 0 or (p1.row + p2.row) % 2 != 0:
                    continue
                mid = Position(
                    (p1.col + p2.col) // 2,
                    (p1.row + p2.row) // 2,
                    board_key=key,
                )
                if mid not in pos_set:
                    continue

                v1 = var_by_pos[p1]
                v2 = var_by_pos[mid]
                v3 = var_by_pos[p2]

                t = model.new_bool_var(f"triple_{key}_{triple_counter}")
                triple_counter += 1

                # t is true exactly when all three cells are mines.
                model.add_bool_and([v1, v2, v3]).only_enforce_if([t, s])
                model.add_bool_or([v1.Not(), v2.Not(), v3.Not()]).only_enforce_if(
                    [t.Not(), s]
                )

                coverage[p1].append(t)
                coverage[mid].append(t)
                coverage[p2].append(t)

            # Every mine must belong to at least one equally spaced triple.
            for pos in positions:
                mine = var_by_pos[pos]
                cov = coverage[pos]
                if cov:
                    model.add_bool_or([mine.Not(), *cov]).only_enforce_if(s)
                else:
                    model.add_bool_or([mine.Not()]).only_enforce_if(s)

    def suggest_total(self, info: dict) -> None:
        total_cells = 0
        has_triple = False
        for key in info.get("interactive", []):
            total_cells += info["total"][key]
            width, height = info["size"][key]
            if max(width, height) >= 3:
                has_triple = True

        # 与其他变体一致：默认取约 40% 的格子数作为雷数（5x5 即 10 雷）。
        target = total_cells * 2 // 5
        if has_triple and 0 < target < 3:
            # 非零解至少需要构成一个等距三雷组。
            target = 3
        elif not has_triple:
            target = 0
        info["soft_fn"](target, 0)
