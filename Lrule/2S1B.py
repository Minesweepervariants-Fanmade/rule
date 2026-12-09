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

严格判定（与原作者的补充要求一致）：
- 每个刚体所承受的“自重 + 上方传下来的载荷”的合力作用点必须
  **严格落在其下方支撑区间的内部**。
- 若合力作用点恰好压在支撑区间的端点（例如
      ##
      #_
  的上排 ## 只由左下角雷支撑，质心正好落在接触区右端点），
  则视为不稳定、不符合规则。
- 这一判定与“质心严格位于支撑内部”的分数判定等价；实现中全部用
  整数精确运算表示（规模由 Fraction 给出的分母上界确定），
  不使用任何浮点数。

建模方式：
- 刚体 = 一行中的极大连续雷段 [a, b]。
- 两个相邻行、同一列上的两个雷之间存在接触，接触力只能为压力（>= 0）。
  由于刚体是刚性的，接触压力可沿接触线段任意分布；因此用一个接触单元
  左右两端各一个非负支持力来表示其合力与合力矩（覆盖整条接触线段）。
- 对每个刚体列出两条线性方程：
    竖直力平衡：  sum(下方支持力) - sum(上方压力) = 自重
    绕 z 力矩平衡：sum(下方支持力 * 力臂) - sum(上方压力 * 力臂) = 自重 * 质心横坐标
  其中自重 = 段长，质心横坐标 = 段中点（用 2 倍坐标避免半整数）。
- 严格支撑条件：设该刚体下方实际有雷的列为 c_min..c_max（底边则为其自身
  覆盖范围），支撑区间为 [c_min, c_max + 1]。合力作用点严格位于其中，
  等价于下方支持力不能全部集中在最左端点 c_min 或最右端点 c_max + 1。
- 所有支持力整体放大 SCALE 倍变成整数变量；SCALE 由精确的分母上界
  给出（每向下一层，力/力矩 2x2 子式的行列式绝对值不超过 2*cols），
  不使用浮点近似。

该编码与规则语义一致：任一满足上述力/力矩方程且合力作用点严格位于
支撑内部的非负支持力方案都对应一个严格静力平衡；反之亦然。
"""

from __future__ import annotations

from fractions import Fraction
from typing import TYPE_CHECKING, Dict, List, Tuple

from minesweepervariants.abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board

if TYPE_CHECKING:
    from minesweepervariants.impl.summon.solver import Switch


# CP-SAT 的整数上限是 int64。SCALE 取得过大时，力臂和变量上界的乘积可能溢出；
# 这里留出足够安全余量。
_MAX_SCALE = 10 ** 13

# 在精确分母上界之外再放大一个小倍数，使“严格位于内部”的判定余量足够细，
# 不会因为取整而误判临界稳定的结构（余量 1/(720*总重)）。
_SCALE_FACTOR = 720


def _scale_for(rows: int, cols: int) -> int:
    """返回支持力的精确整数放大倍数。

    精确分数几何：
    - 列 c 的格子占据 [c, c+1]，格心是 c + 1/2；
    - 接触单元的左/右端点分别是 c 和 c+1；
    - 质心横坐标是 (a+b+1)/2。

    把每条力矩方程整体乘以 2 后，所有力臂都是整数（2c、2c+2）。
    对任一分段刚体，从下方支持力中选出两个作为基本解的非零元时，
    对应的 2x2 系数矩阵行列式为两个力臂之差，绝对值不超过 2*cols。
    由于载荷是自顶向下逐行传递的，每经过一层分母最多乘上一个
    不超过 2*cols 的整数；因此 (2*cols)**(rows-1) 是所有可能出现的
    分母的精确上界（用 Fraction 做整数乘法，不引入浮点误差）。
    再乘以 _SCALE_FACTOR，既保持上界整除性，又留出足够细的严格判定余量。

    对特别大的题板，为了避免 CP-SAT 的 int64 溢出，SCALE 截断在
    _MAX_SCALE；此时仍是整数精确运算，只是分母上界取得更保守。
    """
    if rows <= 1 or cols <= 0:
        return _SCALE_FACTOR

    layer = Fraction(2 * cols, 1)  # 每层的精确分母上界
    scale = Fraction(_SCALE_FACTOR, 1)
    limit = Fraction(_MAX_SCALE, 1)
    for _ in range(rows - 1):
        scale *= layer
        if scale > limit:
            return _MAX_SCALE
    return int(scale)


class Rule2S1B(AbstractMinesRule):
    """[2S1B] 分段平衡：分段刚体在重力下的完整静力平衡。"""

    id = "2S1B"
    name = "Segment Balance"
    name.zh_CN = "分段平衡"
    doc = (
        "Left rule. Each maximal horizontal run of mines in a row is a rigid body "
        "of unit-mass mines. Under downward gravity the whole board must admit a "
        "complete static equilibrium: the bottom edge is a complete plane, while "
        "the other three edges are empty and provide no support. The resultant "
        "load of every body must lie strictly inside its support interval; a body "
        "resting exactly on a support boundary is unstable."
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

                    # 严格支撑：合力作用点不能恰好压在支撑区间的端点。
                    # 底边的支撑覆盖刚体自身范围 [a, b+1]，其质心必然严格在内部，
                    # 因此底边刚体无需额外的严格约束。
                    if r == bottom:
                        continue

                    self._add_strict_support(
                        model, s, blk, key, r, a, b, contacts, mine, below_force
                    )

    # ------------------------------------------------------------------
    # 严格支撑条件
    # ------------------------------------------------------------------
    def _add_strict_support(
        self,
        model,
        s,
        blk,
        key: str,
        r: int,
        a: int,
        b: int,
        contacts: Dict[Tuple[int, int], Tuple[object, object]],
        mine: Dict[Tuple[int, int], object],
        below_force: List[object],
    ) -> None:
        """要求下方支持力的合力作用点严格位于支撑区间内部。

        设实际有支撑的列为 c_min..c_max。由于所有下方支持力的力臂都落在
        [c_min, c_max+1] 内，合力作用点严格位于内部当且仅当：
          - 不是所有支持力都集中在最左端点 c_min；
          - 不是所有支持力都集中在最右端点 c_max+1。
        用整数变量表示时，这两个条件分别等价于
          sum(below) - fL[c_min] >= 1
          sum(below) - fR[c_max] >= 1
        （支持力整体放大了 SCALE 倍，正数至少为 1）。
        """
        supports: List[Tuple[int, object]] = []
        for c in range(a, b + 1):
            below_mine = mine.get((r + 1, c))
            if below_mine is None:
                continue
            if (r, c) not in contacts:
                continue
            supports.append((c, below_mine))

        if not supports:
            # 没有任何支撑：力平衡方程本身就会让该刚体不可行。
            return

        # leftmost[c] = 支撑列 c 为最左支撑；rightmost[c] = 最右支撑。
        leftmost: Dict[int, object] = {}
        rightmost: Dict[int, object] = {}
        earlier: List[object] = []
        for c, sup in supports:
            is_left = model.new_bool_var(f"2S1B_lm_{key}_{r}_{a}_{b}_{c}")
            # is_left <= sup
            model.add(is_left <= sup).only_enforce_if(s)
            # is_left <= 1 - sup'  (所有更左侧的支撑列)
            for prev in earlier:
                model.add(is_left + prev <= 1).only_enforce_if(s)
            # sup - sum(更左侧支撑) <= is_left
            model.add(is_left >= sup - sum(earlier)).only_enforce_if(s)
            leftmost[c] = is_left
            earlier.append(sup)

        later: List[object] = []
        for c, sup in reversed(supports):
            is_right = model.new_bool_var(f"2S1B_rm_{key}_{r}_{a}_{b}_{c}")
            model.add(is_right <= sup).only_enforce_if(s)
            for nxt in later:
                model.add(is_right + nxt <= 1).only_enforce_if(s)
            model.add(is_right >= sup - sum(later)).only_enforce_if(s)
            rightmost[c] = is_right
            later.append(sup)

        force_sum = sum(below_force)
        for c, _sup in supports:
            f_left, f_right = contacts[(r, c)]
            model.add(force_sum - f_left >= 1).only_enforce_if(
                [s, blk, leftmost[c]]
            )
            model.add(force_sum - f_right >= 1).only_enforce_if(
                [s, blk, rightmost[c]]
            )
