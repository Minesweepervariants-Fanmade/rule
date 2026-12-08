#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[KFC] 鸡块与薯条：盘面中的雷被分成若干鸡块和薯条。

* 鸡块：一个四连通雷区，面积在 [ceil((n+1)/2), n] 内（n 为棋盘较短边），
  且形状不能是宽为 1 的矩形（即不能是一条直线）。
* 薯条：一个宽为 1、长度至少为 2 的矩形雷区。
* 不同鸡块/薯条之间不能四连通（可以斜角相邻），即它们就是极大的四连通雷区。
* 所有鸡块形状相同（仅允许旋转，不允许镜像）；所有薯条形状相同（仅允许旋转），
  因此所有薯条长度一致。
* 薯条数量恰好是鸡块数量的 2 倍，且至少有一个鸡块。

约束建模思路：
    枚举所有可能的鸡块形状（按旋转去重，且排除直线）及其在棋盘上的所有平移
    放置，以及所有可能的 1×k 薯条放置。用一个精确覆盖模型选择若干互不重叠、
    且互不四连通的放置，使每个雷格恰好被一个放置覆盖。再用“形状/长度族”变量
    保证所有鸡块形状相同、所有薯条长度相同，并约束薯条数量为鸡块的两倍。

作者: 饿魔茶茶 (3507742359)
最后编辑时间: 2026-12-08 17:12:00
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, FrozenSet, List, Set, Tuple

from minesweepervariants.abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board

if TYPE_CHECKING:
    from minesweepervariants.impl.summon.solver import Switch

Cell = Tuple[int, int]
Cells = FrozenSet[Cell]

# 固定多联骨牌 / 单面多联骨牌缓存。键为面积，值为规范化后的格子集合。
_FIXED_CACHE: Dict[int, Set[Cells]] = {}
_ONE_SIDED_CACHE: Dict[int, List[Cells]] = {}


def _normalize(cells: Set[Cell] | Cells) -> Cells:
    """平移格子集合，使其最小行、最小列均为 0。"""
    min_row = min(row for row, _ in cells)
    min_col = min(col for _, col in cells)
    return frozenset((row - min_row, col - min_col) for row, col in cells)


def _rotate_once(cells: Cells) -> Cells:
    """顺时针旋转 90 度后重新平移归一化。"""
    return _normalize({(col, -row) for row, col in cells})


def _rotation_canonical(cells: Cells) -> Cells:
    """在 4 个旋转中等价地选出唯一代表（仅旋转，不含镜像）。"""
    rotations = []
    current = _normalize(cells)
    for _ in range(4):
        rotations.append(current)
        current = _rotate_once(current)
    return min(rotations, key=lambda shape: tuple(sorted(shape)))


def _fixed_polyominoes(size: int) -> Set[Cells]:
    """返回所有面积恰为 size 的固定多联骨牌（平移去重）。"""
    cached = _FIXED_CACHE.get(size)
    if cached is not None:
        return cached
    if size <= 1:
        result = {frozenset({(0, 0)})}
    else:
        result = set()
        for shape in _fixed_polyominoes(size - 1):
            for row, col in shape:
                for d_row, d_col in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    neighbor = (row + d_row, col + d_col)
                    if neighbor in shape:
                        continue
                    result.add(_normalize(shape | {neighbor}))
    _FIXED_CACHE[size] = result
    return result


def _one_sided_shapes(size: int) -> List[Cells]:
    """返回面积恰为 size 的单面多联骨牌（旋转视为同一形状，镜像不合并）。"""
    cached = _ONE_SIDED_CACHE.get(size)
    if cached is not None:
        return cached
    unique: Dict[Cells, Cells] = {}
    for shape in _fixed_polyominoes(size):
        canonical = _rotation_canonical(shape)
        unique[canonical] = canonical
    result = list(unique.values())
    _ONE_SIDED_CACHE[size] = result
    return result


def _is_straight(shape: Cells) -> bool:
    """判断形状是否为宽为 1 的矩形（水平或竖直直线）。"""
    rows = {row for row, _ in shape}
    cols = {col for _, col in shape}
    return len(rows) == 1 or len(cols) == 1


def _orientations(shape: Cells) -> List[Cells]:
    """返回 shape 的所有不同旋转方向。"""
    result: List[Cells] = []
    current = _normalize(shape)
    for _ in range(4):
        if current not in result:
            result.append(current)
        current = _rotate_once(current)
    return result


def _placements(shape: Cells, rows: int, cols: int, valid: Set[Cell]) -> List[Cells]:
    """返回 shape 在棋盘内、且只覆盖有效格子的所有平移放置。"""
    result: List[Cells] = []
    seen: Set[Cells] = set()
    for orientation in _orientations(shape):
        height = max(row for row, _ in orientation) + 1
        width = max(col for _, col in orientation) + 1
        if height > rows or width > cols:
            continue
        for d_row in range(rows - height + 1):
            for d_col in range(cols - width + 1):
                cells = frozenset(
                    (row + d_row, col + d_col) for row, col in orientation
                )
                if cells <= valid and cells not in seen:
                    seen.add(cells)
                    result.append(cells)
    return result


def _bar_placements(length: int, rows: int, cols: int, valid: Set[Cell]) -> List[Cells]:
    """返回长度 length 的水平/竖直 1×length 矩形放置。"""
    result: List[Cells] = []
    if length <= cols:
        for row in range(rows):
            for start in range(cols - length + 1):
                cells = frozenset((row, start + offset) for offset in range(length))
                if cells <= valid:
                    result.append(cells)
    if length <= rows:
        for start in range(rows - length + 1):
            for col in range(cols):
                cells = frozenset((start + offset, col) for offset in range(length))
                if cells <= valid:
                    result.append(cells)
    return result


class RuleKFC(AbstractMinesRule):
    id = "KFC"
    name = "KFC"
    name.zh_CN = "鸡块与薯条"
    doc = (
        "There are several nuggets and fries on the board. A nugget is a "
        "4-connected mine region with area between ceil((n+1)/2) and n "
        "(n is the shorter board side) that is not a width-1 rectangle. "
        "A fry is a 1-cell-wide rectangular mine region of length at least 2. "
        "All nuggets and fries are pairwise not 4-adjacent (diagonal contact is "
        "allowed). All nuggets are congruent under rotation, and all fries are "
        "congruent under rotation. The number of fries is always twice the "
        "number of nuggets, and there is at least one nugget."
    )
    doc.zh_CN = (
        "盘面中有若干鸡块和薯条，鸡块为大于等于(n+1)/2且小于等于n且不是宽为1的"
        "矩形的四连通雷区，n为题版最短长度，薯条为长度大于等于2宽为1的矩形雷区，"
        "所有鸡块和薯条不能四连通(可以斜角相连)，所有鸡块以及薯条分别完全相同"
        "(仅允许旋转)，薯条的数量总是鸡块数量的2倍，且题版上至少有一个鸡块"
    )
    author = ("饿魔茶茶", 3507742359)
    tags = ["Creative", "Global", "Construction", "Connectivity", "Strict Shape"]
    creation_time = "2026-12-08 17:12:00"

    def create_constraints(self, board: Board, switch: 'Switch') -> None:
        model = board.get_model()
        s = switch.get(model, self)

        for key in board.get_interactive_keys():
            positions: List[Tuple[object, object]] = [
                (pos, var)
                for pos, var in board(
                    key=key, target="NF", mode="variable", special="raw"
                )
                if var is not None
            ]
            if not positions:
                continue

            size = board.get_config(key, "size")
            rows, cols = size.rows, size.cols
            n = min(rows, cols)
            lower = (n + 2) // 2
            valid: Set[Cell] = {(pos.row, pos.col) for pos, _ in positions}
            mine_var: Dict[Cell, object] = {
                (pos.row, pos.col): var for pos, var in positions
            }

            # 鸡块候选：面积 lower..n、非直线、所有平移放置。
            nugget_places: List[Tuple[Cells, Cells]] = []
            for area in range(lower, n + 1):
                for shape in _one_sided_shapes(area):
                    if _is_straight(shape):
                        continue
                    for cells in _placements(shape, rows, cols, valid):
                        nugget_places.append((shape, cells))

            # 薯条候选：长度 >= 2 的 1×k 矩形。
            fry_places: List[Tuple[int, Cells]] = []
            for length in range(2, max(rows, cols) + 1):
                for cells in _bar_placements(length, rows, cols, valid):
                    fry_places.append((length, cells))

            if not nugget_places or not fry_places:
                # 该题板不可能满足规则；规则启用时直接矛盾。
                model.add(s == 0)
                continue

            nugget_vars = [
                model.new_bool_var(f"KFC_nugget_{key}_{index}")
                for index in range(len(nugget_places))
            ]
            fry_vars = [
                model.new_bool_var(f"KFC_fry_{key}_{index}")
                for index in range(len(fry_places))
            ]

            # 所有鸡块形状相同；所有薯条长度相同。
            use_shape: Dict[Cells, object] = {}
            for shape, _ in nugget_places:
                if shape not in use_shape:
                    use_shape[shape] = model.new_bool_var(
                        f"KFC_shape_{key}_{len(use_shape)}"
                    )
            model.add_exactly_one(list(use_shape.values())).only_enforce_if([s])
            for index, (shape, _) in enumerate(nugget_places):
                model.add_implication(
                    nugget_vars[index], use_shape[shape]
                ).only_enforce_if([s])

            use_length: Dict[int, object] = {}
            for length, _ in fry_places:
                if length not in use_length:
                    use_length[length] = model.new_bool_var(
                        f"KFC_length_{key}_{length}"
                    )
            model.add_exactly_one(list(use_length.values())).only_enforce_if([s])
            for index, (length, _) in enumerate(fry_places):
                model.add_implication(
                    fry_vars[index], use_length[length]
                ).only_enforce_if([s])

            # 薯条数量 = 2 × 鸡块数量，且至少有一个鸡块。
            nugget_count = sum(nugget_vars)
            fry_count = sum(fry_vars)
            model.add(fry_count == 2 * nugget_count).only_enforce_if([s])
            model.add(nugget_count >= 1).only_enforce_if([s])

            # 精确覆盖：每个雷格恰好属于一个放置，非雷格不属于任何放置。
            coverage: Dict[Cell, List[object]] = {cell: [] for cell in valid}
            for index, (_, cells) in enumerate(nugget_places):
                for cell in cells:
                    coverage[cell].append(nugget_vars[index])
            for index, (_, cells) in enumerate(fry_places):
                for cell in cells:
                    coverage[cell].append(fry_vars[index])

            for pos, var in positions:
                cell = (pos.row, pos.col)
                model.add(sum(coverage[cell]) == var).only_enforce_if([s])

            # 不同的鸡块/薯条不能四连通：若两个相邻格都是雷，则必须由同一个
            # 放置同时覆盖它们（等价于它们属于同一连通块）。
            for row, col in valid:
                for d_row, d_col in ((1, 0), (0, 1)):
                    neighbor = (row + d_row, col + d_col)
                    if neighbor not in valid:
                        continue
                    shared: List[object] = [
                        nugget_vars[index]
                        for index, (_, cells) in enumerate(nugget_places)
                        if (row, col) in cells and neighbor in cells
                    ]
                    shared.extend(
                        fry_vars[index]
                        for index, (_, cells) in enumerate(fry_places)
                        if (row, col) in cells and neighbor in cells
                    )
                    model.add(
                        sum(shared) >= mine_var[(row, col)] + mine_var[neighbor] - 1
                    ).only_enforce_if([s])

    def suggest_total(self, info: dict) -> None:
        ub = 0
        min_total = 0
        for key in info["interactive"]:
            ub += info["total"][key]
            cols, rows = info["size"][key]
            n = min(rows, cols)
            if n >= 3:
                lower = (n + 2) // 2
                min_total += max(lower, 3) + 4

        if min_total:
            def hard_constraint(model, total):
                model.add(total >= min_total)

            info["hard_fns"].append(hard_constraint)
        info["soft_fn"](max(min_total, ub * 0.4), 0)
