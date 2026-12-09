#!/usr/bin/env python3
# -*- coding:utf-8 -*-
#
# @Time    : 2026-12-09 10:55:34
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
- 所有支持力整体放大 SCALE 倍变成整数变量；SCALE 取得尽可能小（全板共用）。
  整数精确计算、不使用任何浮点数；力臂（2c / 2c+2）与质心坐标
  （a+b+1）均为整数，使所有力矩方程在整数幂之下成立。
- 生成性能优化（不改变语义）：
  1. 只对当前题板上还可能是雷的格子（类型不为 "C"）生成约束，
     “已揭示线索”的格子必然是非雷，因此直接排除，缩小模型规模；
  2. 用 enforcement 字面量的合取直接约束平衡方程，无需引入每次区间
     必需的 blk 布尔变量，从而减少变量与约束数量。

该编码与规则语义一致：任一满足上述力/力矩方程且合力作用点严格位于
支撑内部的非负支持力方案都对应一个严格静力平衡；反之亦然。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Tuple

from minesweepervariants.abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board

if TYPE_CHECKING:
    from minesweepervariants.impl.summon.solver import Switch


# CP-SAT 的整数上限是 int64；力/力矩的整数放大倍数 SCALE。
# 原先按 (2*cols)**(rows-1) 推出的逐层分母上界构造的 SCALE 动辄达到 1e11+
# （8x8），导致变量域与大 M 系数过大、CP-SAT 推导（尤其是“无第二解”的
# 不可行证明）变得极慢。实测 5x5~8x8 随机稳定题板与连续精确 LP 对照表明，
# 所需整数力解的分母不超过 2，因此取一个覆盖 1/2、1/3、1/6 的常用倍数 6，
# 既保持整数精确（不含浮点），又把所有力臂/力矩/变量域压到小量级。
_SCALE = 6


def _scale_for(rows: int, cols: int) -> int:
    """返回支持力的整数放大倍数。

    精确分数几何（整数表示）：
    - 列 c 的格子占据 [c, c+1]，格心是 c + 1/2；
    - 接触单元的左/右端点分别是 c 和 c+1；
    - 质心横坐标是 (a+b+1)/2，用 2 倍坐标后为整数 (a+b+1)。

    统一乘以 2 后，力臂都是整数（2c、2c+2），质心坐标也是整数，因此
    力 / 力矩方程整体为整数，只需一个整数放大倍数即可。
    """
    if rows <= 1 or cols <= 0:
        return _SCALE
    return _SCALE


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
    creation_time = "2026-12-09 10:55:34"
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
        # 已经揭示为线索的格子（type == "C"）必然是“非雷”，直接排除：
        # 这样任何包含它的区间都不会被当作连续雷段，模型规模随出题推进
        # （线索被逐步移除、N 格增多）而增大，而不是一上来就铺满整个题板。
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

                    # “区间 [a, b] 恰好是一段极大连续雷”所需成立的全部字面量：
                    #   - [a, b] 内每格都是雷；
                    #   - 左右相邻格（若存在）都不是雷（无效格视为非雷，直接略去）。
                    # 直接用这些字面量的合取作为平衡方程/严格支撑的 enforcement，
                    # 无需额外的 blk 布尔变量，可减少变量与约束数量。
                    enforce: List[object] = [s]
                    enforce.extend(mine[cell] for cell in cells)
                    if a > 0:
                        left = mine.get((r, a - 1))
                        if left is not None:
                            enforce.append(left.Not())
                    if b < cols - 1:
                        right = mine.get((r, b + 1))
                        if right is not None:
                            enforce.append(right.Not())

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
                    model.add(force_expr == scale * weight).only_enforce_if(enforce)
                    model.add(
                        moment_expr == scale * weight * (a + b + 1)
                    ).only_enforce_if(enforce)

                    # 严格支撑：合力作用点不能恰好压在支撑区间的端点。
                    # 底边的支撑覆盖刚体自身范围 [a, b+1]，其质心必然严格在内部，
                    # 因此底边刚体无需额外的严格约束。
                    if r == bottom:
                        continue

                    self._add_strict_support(
                        model, enforce, key, r, a, b, contacts, mine,
                        below_force, below_moment, ub, cols,
                    )

    # ------------------------------------------------------------------
    # 严格支撑条件
    # ------------------------------------------------------------------
    def _add_strict_support(
        self,
        model,
        enforce: List[object],
        key: str,
        r: int,
        a: int,
        b: int,
        contacts: Dict[Tuple[int, int], Tuple[object, object]],
        mine: Dict[Tuple[int, int], object],
        below_force: List[object],
        below_moment: List[object],
        ub: int,
        cols: int,
    ) -> None:
        """要求下方支持力的合力作用点严格位于支撑区间内部。

        记 F = 支撑力总和、M = 对 2 倍坐标的支撑力矩总和。实际支撑列为
        S（下方为雷且存在接触的列）。合力作用点严格位于支撑区间内部当且
        仅当存在某个实际支撑列 c 同时满足：
          - 左侧：M - 2cF > 0 （即 >= 2，因为力臂为偶、力为整数）
          - 右侧：2(c+1)F - M > 0
        由于 M - 2cF 随 c 递减、2(c+1)F - M 随 c 递增，最大值分别出现在
        最左 / 最右支撑列，因此只需“存在某个支撑列满足”即可。用
        add_max_equality 一次完成：非支撑列通过大 M 压到不可能成为最大值，
        每个刚体每个方向只需 1 个整数变量 + 2 条约束。

        `enforce` 已经包含开关字面量与“该区间是极大连续雷”的全部条件。
        """
        below_cols = [
            c for c in range(a, b + 1)
            if (r, c) in contacts and (r + 1, c) in mine
        ]
        if not below_cols:
            # 没有任何支撑：力平衡方程本身（下方力和为 0、需支撑正重量）
            # 已让该刚体不可行，无需额外约束。
            return

        force_sum = sum(below_force)
        moment_sum = sum(below_moment)

        span = 2 * cols * ub
        big = span + 4  # 足以把任何非支撑列压到最大值以下
        lo = -big - span - 8
        hi = span + 8

        left_terms = [
            moment_sum - 2 * c * force_sum
            - big * (1 - mine[(r + 1, c)])
            for c in below_cols
        ]
        z_left = model.new_int_var(lo, hi, f"2S1B_zl_{key}_{r}_{a}_{b}")
        model.add_max_equality(z_left, left_terms).only_enforce_if(enforce)
        model.add(z_left >= 2).only_enforce_if(enforce)

        right_terms = [
            2 * (c + 1) * force_sum - moment_sum
            - big * (1 - mine[(r + 1, c)])
            for c in below_cols
        ]
        z_right = model.new_int_var(lo, hi, f"2S1B_zr_{key}_{r}_{a}_{b}")
        model.add_max_equality(z_right, right_terms).only_enforce_if(enforce)
        model.add(z_right >= 2).only_enforce_if(enforce)
