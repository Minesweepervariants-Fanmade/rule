#!/usr/bin/env python3
# -*- coding:utf-8 -*-
#
# @Time    : 2026-12-09 14:04:00
# @Author  : 咸鱼isbvoh (3898637422)
# @FileName: 1B2S.py
"""
[1B2S] 每行每列的雷的段数恰好相同

规则语义（左线，雷布局全局约束）：
- 每一行（以及每一列）中，雷按“极大连续段”划分；某一段即一段连续雷。
- 本规则要求：存在一个确定的数值 x，使得每一行的雷段数恰好为 x，
  每一列的雷段数也恰好为 x（即所有行的段数、所有列的段数恰好相等）。

建模方式：
- 对每一行 / 每一列，引入布尔变量 S[i]，表示从该位置 i 起有一段雷开始
  （S[i] -> m[i]，S[i] -> ~m[i-1]，m[i] -> S[i] | ~m[i-1]）。
- 某行的段数 = 该行所有段起点布尔变量之和；某列的段数同理。
- 为每一行 / 每一列构建段数整数变量并逐一与第一条线（第一行）的段数相等，
  从而得到“所有行的段数、所有列的段数恰好相同”的完整约束。

该编码与规则语义完全等价：某行的段数正是其雷连续段的极大划分数量。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Tuple

from minesweepervariants.abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board

if TYPE_CHECKING:
    from minesweepervariants.impl.summon.solver import Switch


class Rule1B2S(AbstractMinesRule):
    """[1B2S] 每行每列的雷的段数恰好相同"""

    id = "1B2S"
    name = "Segment Balance"
    name.zh_CN = "段平衡"
    doc = (
        "Left rule. The number of mine segments in each row and each column "
        "must be exactly equal."
    )
    doc.zh_CN = "每行每列的雷的段数恰好相同"
    tags = ["Creative", "Global", "Strict R", "Mine-Position"]
    creation_time = "2026-12-09 14:04:00"
    author = ("咸鱼isbvoh", 3898637422)

    def create_constraints(self, board: 'Board', switch: 'Switch') -> None:
        model = board.get_model()
        s = switch.get(model, self)
        for key in board.get_interactive_keys():
            self._build_key(model, board, s, key)

    # ------------------------------------------------------------------
    # 单个交互题板：逐行 / 逐列计数雷段并全部相等
    # ------------------------------------------------------------------
    def _build_key(self, model, board: 'Board', s, key: str) -> None:
        bound = board.boundary(key=key)
        rows = bound.row + 1
        cols = bound.col + 1
        if rows <= 0 or cols <= 0:
            return

        # 雷变量（无效格 / 遮罩格不在字典里，视为非雷；已揭示线索
        # （type == "C"）必然是“非雷”，直接排除）。
        mine: Dict[Tuple[int, int], object] = {}
        for r in range(rows):
            for c in range(cols):
                pos = board.get_pos(r, c, key=key)
                if pos is None:
                    continue
                if board.get_type(pos, special='raw') == "C":
                    continue
                mv = board.get_variable(pos)
                if mv is not None:
                    mine[(r, c)] = mv
        if not mine:
            return

        # 先收集所有行的段数变量，再收集所有列的段数变量，逐一与第一行相等。
        lines: List[object] = []
        for r in range(rows):
            line: List[object] = [mine.get((r, c)) for c in range(cols)]
            lines.append(self._add_line(model, line, key, f"r{r}", s))
        for c in range(cols):
            line = [mine.get((r, c)) for r in range(rows)]
            lines.append(self._add_line(model, line, key, f"c{c}", s))

        ref_seg = lines[0]
        for seg in lines[1:]:
            model.add(seg == ref_seg).only_enforce_if(s)

    # ------------------------------------------------------------------
    # 单条线（行 / 列）的雷段数变量
    # ------------------------------------------------------------------
    def _add_line(self, model, line: List[object], key: str, idx: str, s) -> object:
        starts: List[object] = []
        n = len(line)
        for i in range(n):
            mv = line[i]
            prev = line[i - 1] if i > 0 else None
            st = model.new_bool_var(f"1B2S_s_{key}_{idx}_{i}")
            starts.append(st)
            if mv is None:
                model.add(st == 0).only_enforce_if(s)
            else:
                model.add_bool_or([st.Not(), mv]).only_enforce_if(s)
            if prev is not None:
                model.add_bool_or([st.Not(), prev.Not()]).only_enforce_if(s)
            if mv is not None:
                if prev is None:
                    model.add_bool_or([mv.Not(), st]).only_enforce_if(s)
                else:
                    # m[i] -> (S[i] | m[i-1])，即 (not m[i] | S[i] | m[i-1])
                    model.add_bool_or([mv.Not(), st, prev]).only_enforce_if(s)

        seg = model.new_int_var(0, n, f"1B2S_seg_{key}_{idx}")
        model.add(sum(starts) == seg).only_enforce_if(s)
        return seg
