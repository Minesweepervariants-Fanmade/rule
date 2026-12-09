#!/usr/bin/env python3
# -*- coding:utf-8 -*-
#
# @Time    : 2026-12-09 13:35:28
# @Author  : NT (2201963934)
# @FileName: 2S1D.py
"""
[2S1D] 砖墙 (Brick Wall)

规则语义（左线，雷布局全局约束）：
- 每行都是由若干个 2x1 横向块（左右相邻的两个雷）组成的。
- 可以相邻：同一行的多个 2x1 横向块可以左右相邻排列
  （例如一行 "####" 表示由两个相邻的 2x1 横向块组成）。

建模方式：
- 对每一行，以“块起点”列 c 引入布尔变量 B[c]（块覆盖列 c 与 c+1）。
- 块起点的语义约束：
    B[c] -> m[c] & m[c+1] & ~B[c-1]
    m[c] -> B[c] | B[c-1]   （B[-1] / B[cols-1] 视为 False）
- 由此保证每一行内所有雷都成对出现（组成若干个 2x1 横向块），且块不会重叠。

该编码与规则语义完全等价：雷集是若干个互不重叠的横向 2x1 块的并集，
即每行的连续雷段长度均为偶数（相邻块被允许）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, Tuple

from minesweepervariants.abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board

if TYPE_CHECKING:
    from minesweepervariants.impl.summon.solver import Switch


class Rule2S1D(AbstractMinesRule):
    """[2S1D] 砖墙：每行由若干个 2x1 横向块组成。"""

    id = "2S1D"
    name = "Brick Wall"
    name.zh_CN = "砖墙"
    doc = (
        "Left rule. Every row is composed of several 2x1 horizontal blocks "
        "(pairs of horizontally adjacent mines); such blocks may be adjacent "
        "to each other."
    )
    doc.zh_CN = "砖墙：每行都是由若干个2x1横向块组成的。可以相邻。"
    tags = ["Creative", "Global", "Mine-Position"]
    creation_time = "2026-12-09 13:35:28"
    author = ("NT", 2201963934)

    def create_constraints(self, board: 'Board', switch: 'Switch'):
        model = board.get_model()
        s = switch.get(model, self)
        for key in board.get_interactive_keys():
            self._build_key(model, board, s, key)

    # ------------------------------------------------------------------
    # 单个交互题板
    # ------------------------------------------------------------------
    def _build_key(self, model, board: 'Board', s, key: str) -> None:
        bound = board.boundary(key=key)
        rows = bound.row + 1
        cols = bound.col + 1
        if rows <= 0 or cols <= 0:
            return

        # 雷变量（无效格 / 遮罩格不在字典里，视为非雷、不成块；已揭示线索
        # （type == "C"）必然是“非雷”，直接排除）。
        mine: Dict[Tuple[int, int], object] = {}
        for r in range(rows):
            for c in range(cols):
                pos = board.get_pos(r, c, key=key)
                if pos is None:
                    continue
                if board.get_type(pos, special='raw') == "C":
                    continue
                var = board.get_variable(pos)
                if var is not None:
                    mine[(r, c)] = var
        if not mine:
            return

        for r in range(rows):
            prev_b: object = None  # B[r][c-1]
            for c in range(cols - 1):
                b = model.new_bool_var(f"2S1D_b_{key}_{r}_{c}")
                left = mine.get((r, c))
                right = mine.get((r, c + 1))
                # B[c] -> m[c]
                if left is not None:
                    model.add_bool_or([b.Not(), left]).only_enforce_if(s)
                # B[c] -> m[c+1]
                if right is not None:
                    model.add_bool_or([b.Not(), right]).only_enforce_if(s)
                # B[c] -> ~B[c-1]（块不允许重叠）
                if c > 0 and prev_b is not None:
                    model.add_bool_or([b.Not(), prev_b.Not()]).only_enforce_if(s)
                # m[c] -> B[c] | B[c-1]
                cur = left
                if cur is not None:
                    if prev_b is None:
                        # c == 0，B[-1] 视为 False
                        model.add_bool_or([cur.Not(), b]).only_enforce_if(s)
                    else:
                        model.add_bool_or([cur.Not(), b, prev_b]).only_enforce_if(s)
                prev_b = b
            # m[cols-1] -> B[cols-2]
            if cols > 1 and prev_b is not None:
                last = mine.get((r, cols - 1))
                if last is not None:
                    model.add_bool_or([last.Not(), prev_b]).only_enforce_if(s)
            elif cols <= 1:
                # 宽度不足 2 时无法容纳任何 2x1 横向块
                for c in range(cols):
                    var = mine.get((r, c))
                    if var is not None:
                        model.add(var == 0).only_enforce_if(s)
