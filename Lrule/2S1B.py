#!/usr/bin/env python3
# -*- coding:utf-8 -*-
#
# @Time    : 2026-12-08 23:13:00
# @Author  : NT (2201963934)
# @FileName: 2S1B.py
"""
[2S1B] 分段平衡 (Segment Balance)

规则语义（左线，雷布局全局约束）：
- 把每一行中“连续的一段雷”看成一个刚体（刚体质量 = 该段雷数，每个雷质量为 1）。
- 所有刚体都受竖直向下的重力。
- 题板底边是一整块完整平面（可以托住最下面一行的任意刚体）；
  另外三边（上、左、右）是空的，不提供任何支撑。
- 整个题板必须能够保持静力平衡：存在一组非负的接触支持力，
  使每个刚体同时满足竖直方向受力平衡与绕 z 轴（垂直于题板）的力矩平衡。

建模方式（与上述物理定义等价）：
- 刚体 = 一行中的极大连续雷段 [a, b]。
- 两个相邻行、同一列上的两个雷之间存在接触，接触力只能为压力（>= 0）。
  由于刚体是刚性的，接触压力可沿接触线段任意分布；因此用一个接触单元
  左右两端各一个非负支持力来表示其合力与合力矩（覆盖整条接触线段）。
- 对每个刚体列出两条线性方程：
    竖直力平衡：  sum(下方支持力) - sum(上方压力) = 自重
    绕 z 力矩平衡：sum(下方支持力 * 力臂) - sum(上方压力 * 力臂) = 自重 * 质心横坐标
  其中自重 = 段长，质心横坐标 = 段中点（用 2 倍坐标避免半整数）。
- 题板底边为完整平面：最下面一行的刚体由地面在其覆盖范围内提供支持力。
- 其余三边不提供支持：不建立任何边界支持力。
- 所有支持力用整数变量表示，并整体放大 SCALE 倍；SCALE 取足够大，
  使这些线性方程的所有有理数解都能用整数精确表示（见 _scale_for）。

该编码与规则语义一致：任一满足上述力/力矩方程的整数支持力方案都对应一个
静力平衡；反之，任一静力平衡都可由这些接触单元上的压力分布实现。整数放大
倍数按题板规模选取，用来精确表示基本解中出现的分母（见 _scale_for）。
"""

from __future__ import annotations

from math import gcd
from typing import TYPE_CHECKING, Dict, List, Tuple

from minesweepervariants.abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board

if TYPE_CHECKING:
    from minesweepervariants.impl.summon.solver import Switch


def _lcm(a: int, b: int) -> int:
    return a // gcd(a, b) * b


def _scale_for(rows: int, cols: int) -> int:
    """为支持力选择的整数放大倍数。

    支持力满足的是整数系数的线性方程组，其基本解的分母来自系数矩阵的子式。
    对本题板规模（<= 8）来说，分母都很小；这里取 6 * lcm(1..2*max)，
    足以覆盖所有可能出现的分母，同时保持系数较小、求解更快。
    对异常大的题板做一个安全上限，避免整数溢出。
    """
    max_dim = max(rows, cols)
    scale = 6
    for i in range(1, 2 * max_dim + 1):
        scale = _lcm(scale, i)
        if scale > 10 ** 12:
            break
    if scale * rows * cols > 4 * 10 ** 18:
        scale = 720720
    return scale


class Rule2S1B(AbstractMinesRule):
    """[2S1B] 分段平衡：分段刚体在重力下的完整静力平衡。"""

    id = "2S1B"
    name = "Segment Balance"
    name.zh_CN = "分段平衡"
    doc = (
        "Left rule. Each maximal horizontal run of mines in a row is a rigid body "
        "of unit-mass mines. Under downward gravity the whole board must admit a "
        "complete static equilibrium: the bottom edge is a complete plane, while "
        "the other three edges are empty and provide no support."
    )
    doc.zh_CN = (
        "分段平衡：左线，每行每段连续雷视为一个整体，每个雷的质量为1，"
        "整体受到向下的重力，整个题板保持静力平衡。"
        "题版底边视为完整平面，其他三边视为棍木（空格）"
    )
    tags = ["Creative", "Global", "Strict R", "Mine-Position"]
    creation_time = "2026-12-08 23:13:00"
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

        # 雷变量（无效格 / 遮罩格不在字典里，视为非雷、不提供支撑）
        mine: Dict[Tuple[int, int], object] = {}
        for r in range(rows):
            for c in range(cols):
                pos = board.get_pos(r, c, key=key)
                if pos is None:
                    continue
                var = board.get_variable(pos)
                if var is not None:
                    mine[(r, c)] = var
        if not mine:
            return

        scale = _scale_for(rows, cols)
        # 任一接触上的支持力不会超过总雷数（每个雷质量 1）。
        ub = scale * rows * cols

        # 相邻两行同一列之间的接触力：左右端点各一个非负变量。
        # 力臂（2 倍坐标）：左端 = 2c，右端 = 2c + 2。
        contacts: Dict[Tuple[int, int], Tuple[object, object]] = {}
        for r in range(rows - 1):
            for c in range(cols):
                m1 = mine.get((r, c))
                m2 = mine.get((r + 1, c))
                if m1 is None or m2 is None:
                    continue
                f_left = model.new_int_var(0, ub, f"2S1B_fL_{key}_{r}_{c}")
                f_right = model.new_int_var(0, ub, f"2S1B_fR_{key}_{r}_{c}")
                # 只有两个格子都是雷时才有接触，否则支持力必须为 0。
                model.add(f_left <= ub * m1).only_enforce_if(s)
                model.add(f_left <= ub * m2).only_enforce_if(s)
                model.add(f_right <= ub * m1).only_enforce_if(s)
                model.add(f_right <= ub * m2).only_enforce_if(s)
                contacts[(r, c)] = (f_left, f_right)

        # 底边完整平面：最下面一行的每个雷格都能从地面获得支持力。
        ground: Dict[int, Tuple[object, object]] = {}
        bottom = rows - 1
        for c in range(cols):
            m = mine.get((bottom, c))
            if m is None:
                continue
            g_left = model.new_int_var(0, ub, f"2S1B_gL_{key}_{c}")
            g_right = model.new_int_var(0, ub, f"2S1B_gR_{key}_{c}")
            model.add(g_left <= ub * m).only_enforce_if(s)
            model.add(g_right <= ub * m).only_enforce_if(s)
            ground[c] = (g_left, g_right)

        # 枚举所有可能的刚体区间 [a, b]，当它恰好是一段极大连续雷时施加平衡方程。
        for r in range(rows):
            for a in range(cols):
                for b in range(a, cols):
                    cells = [(r, c) for c in range(a, b + 1)]
                    if any(cell not in mine for cell in cells):
                        continue

                    # blk = 区间内全为雷，且左右邻格都不是雷（无效格视为非雷）。
                    lits: List[Tuple[object, bool]] = [(mine[cell], True) for cell in cells]
                    if a > 0:
                        left = mine.get((r, a - 1))
                        if left is not None:
                            lits.append((left, False))
                    if b < cols - 1:
                        right = mine.get((r, b + 1))
                        if right is not None:
                            lits.append((right, False))

                    blk = model.new_bool_var(f"2S1B_blk_{key}_{r}_{a}_{b}")
                    enforce = [var if positive else var.Not() for var, positive in lits]
                    # 所有条件成立 => blk = 1
                    model.add(blk == 1).only_enforce_if(enforce)
                    # blk = 1 => 每个条件成立
                    for var, positive in lits:
                        if positive:
                            model.add(blk <= var)
                        else:
                            model.add(blk + var <= 1)

                    below_force: List[object] = []
                    below_moment: List[object] = []
                    above_force: List[object] = []
                    above_moment: List[object] = []

                    if r == bottom:
                        for c in range(a, b + 1):
                            g_left, g_right = ground[c]
                            below_force.extend([g_left, g_right])
                            below_moment.extend([2 * c * g_left, (2 * c + 2) * g_right])
                    else:
                        for c in range(a, b + 1):
                            pair = contacts.get((r, c))
                            if pair is None:
                                continue
                            f_left, f_right = pair
                            below_force.extend([f_left, f_right])
                            below_moment.extend([2 * c * f_left, (2 * c + 2) * f_right])

                    if r > 0:
                        for c in range(a, b + 1):
                            pair = contacts.get((r - 1, c))
                            if pair is None:
                                continue
                            f_left, f_right = pair
                            above_force.extend([f_left, f_right])
                            above_moment.extend([2 * c * f_left, (2 * c + 2) * f_right])

                    weight = b - a + 1
                    force_expr = sum(below_force) - sum(above_force)
                    moment_expr = sum(below_moment) - sum(above_moment)
                    # 质心 2 倍横坐标 = (a + b + 1)，因此力矩右端为 weight * (a + b + 1)。
                    model.add(force_expr == scale * weight).only_enforce_if([s, blk])
                    model.add(
                        moment_expr == scale * weight * (a + b + 1)
                    ).only_enforce_if([s, blk])
