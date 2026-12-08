#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[S&M] 日月同辉 (Sun & Moon)

左线规则。场上必定存在一个太阳和一个月亮：
* 太阳是一个孤立的 2x2 雷区（四连通分量恰好为 2x2）。
* 月亮是一个孤立的 2x3 矩形去掉一条长边中格后的 5 格雷区
  （即 Minecraft 矿车合成配方形状 ``#.# / ###`` 的任意旋转/翻转）。
* 除太阳、月亮外，任何四连通雷区都不能与它们形状相同。

太阳和月亮都会发光，光的范围与 [1E@] 一致（沿格心连线以直线传播、
被雷阻挡，仅擦到格子角点不算照射）；光本身不照射自己的雷区；被阳光照射到的
雷雷值 +1，被月光照射到的雷雷值 -1；太阳与月亮的光不能照射到彼此。

实现说明：光源为一个雷区（所有其格子同时作为发射源，发射源所在雷区内不计
被照射）。光沿格心之间的直线向外传播，途经的雷格（发射源自身除外）阻挡光线；
进入目标格的射线若恰好从格子角点进入则视为未照射。
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import TYPE_CHECKING, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from ....abs.Lrule import AbstractMinesRule

if TYPE_CHECKING:
    from minesweepervariants.board import Board, Position
    from minesweepervariants.impl.summon.solver import Switch

Cell = Tuple[int, int]  # (row, col)

_DIRS4: Tuple[Cell, ...] = ((1, 0), (-1, 0), (0, 1), (0, -1))

# 月亮的 4 种朝向：2x3 / 3x2 去掉长边中格
_MOON_SHAPES: Tuple[frozenset[Cell], ...] = (
    frozenset({(0, 0), (0, 2), (1, 0), (1, 1), (1, 2)}),
    frozenset({(0, 0), (0, 1), (0, 2), (1, 0), (1, 2)}),
    frozenset({(0, 0), (0, 1), (1, 0), (2, 0), (2, 1)}),
    frozenset({(0, 0), (0, 1), (1, 1), (2, 0), (2, 1)}),
)

_RAY_CACHE: Dict[Tuple[int, int], Dict[Tuple[Cell, Cell], Optional[List[Cell]]]] = {}


def _outside_neighbors(shape: Iterable[Cell], rows: int, cols: int) -> Set[Cell]:
    """形状格的四邻域中、在棋盘内且不属于形状的格子。"""
    members = set(shape)
    result: Set[Cell] = set()
    for r, c in members:
        for dr, dc in _DIRS4:
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in members:
                result.add((nr, nc))
    return result


def _sun_placements(rows: int, cols: int) -> List[frozenset[Cell]]:
    return [
        frozenset({(r, c), (r, c + 1), (r + 1, c), (r + 1, c + 1)})
        for r in range(rows - 1)
        for c in range(cols - 1)
    ]


def _moon_placements(rows: int, cols: int) -> List[frozenset[Cell]]:
    result: List[frozenset[Cell]] = []
    for shape in _MOON_SHAPES:
        height = max(r for r, _ in shape) + 1
        width = max(c for _, c in shape) + 1
        for r0 in range(rows - height + 1):
            for c0 in range(cols - width + 1):
                result.append(frozenset((r0 + r, c0 + c) for r, c in shape))
    return result


def _entry_blockers(sr: int, sc: int, tr: int, tc: int) -> Optional[List[Cell]]:
    """格心 (sr,sc) -> 格心 (tr,tc) 的射线；返回进入目标格前穿过的格子。

    进入目标格的射线若恰好从格子角点进入则视为未照射，返回 None。
    """
    ax = Fraction(2 * sc + 1, 2)
    ay = Fraction(2 * sr + 1, 2)
    bx = Fraction(2 * tc + 1, 2)
    by = Fraction(2 * tr + 1, 2)
    dx = bx - ax
    dy = by - ay
    if dx == 0 and dy == 0:
        return None

    def _entry(a: Fraction, lo: Fraction, hi: Fraction, d: Fraction) -> Fraction:
        if a < lo:
            return (lo - a) / d
        if a > hi:
            return (hi - a) / d
        return Fraction(0)

    ux = _entry(ax, Fraction(tc), Fraction(tc + 1), dx)
    uy = _entry(ay, Fraction(tr), Fraction(tr + 1), dy)
    u = max(ux, uy, Fraction(0))
    if u <= 0 or u > 1:
        return None

    px = ax + u * dx
    py = ay + u * dy
    if px.denominator == 1 and py.denominator == 1:
        # 从角点进入：不计
        return None

    cuts: Set[Fraction] = {Fraction(0), u}
    if dx != 0:
        lo, hi = (ax, px) if ax < px else (px, ax)
        k = math.floor(lo) + 1
        while k < hi:
            if lo < Fraction(k) < hi:
                cuts.add((Fraction(k) - ax) / dx)
            k += 1
    if dy != 0:
        lo, hi = (ay, py) if ay < py else (py, ay)
        k = math.floor(lo) + 1
        while k < hi:
            if lo < Fraction(k) < hi:
                cuts.add((Fraction(k) - ay) / dy)
            k += 1

    ordered = sorted(cuts)
    blockers: List[Cell] = []
    for u1, u2 in zip(ordered, ordered[1:]):
        mid = (u1 + u2) / 2
        x = ax + mid * dx
        y = ay + mid * dy
        cell = (math.floor(y), math.floor(x))
        if cell != (sr, sc) and cell != (tr, tc):
            if cell not in blockers:
                blockers.append(cell)
    return blockers


def _rays_for_size(rows: int, cols: int) -> Dict[Tuple[Cell, Cell], Optional[List[Cell]]]:
    key = (rows, cols)
    if key in _RAY_CACHE:
        return _RAY_CACHE[key]
    rays: Dict[Tuple[Cell, Cell], Optional[List[Cell]]] = {}
    cells = [(r, c) for r in range(rows) for c in range(cols)]
    for s in cells:
        for t in cells:
            if s == t:
                continue
            rays[(s, t)] = _entry_blockers(s[0], s[1], t[0], t[1])
    if len(_RAY_CACHE) > 8:
        _RAY_CACHE.clear()
    _RAY_CACHE[key] = rays
    return rays


def _cell_set(shape: Iterable[Cell]) -> Set[Cell]:
    return set(shape)


class RuleSM(AbstractMinesRule):
    id = "S&M"
    name = "Sun & Moon"
    name.zh_CN = "日月同辉"
    doc = (
        "There is exactly one Sun (an isolated 2x2 mine region) and exactly "
        "one Moon (an isolated 2x3 rectangle with one long-edge middle cell "
        "removed). No other 4-connected mine region may have the same shape. "
        "Sunlight gives illuminated mines value +1 and moonlight gives them "
        "value -1; light is blocked by mines, does not light its own region, "
        "ignores corner-only touches, and the Sun and Moon cannot illuminate "
        "each other."
    )
    doc.zh_CN = (
        "【日月同辉】左线规则，场上必定存在一个太阳和一个月亮，太阳是2*2的雷区，"
        "月亮为2*3矩形去除长边中心任意一个格子的雷区(形状与与我的世界中矿车合成配方相同)，"
        "任何四连通雷区不与太阳和月亮相同。太阳和月亮都会发光，光本身不照射自己的雷区，"
        "光的范围同1E@，被阳光照射到的雷的雷值+1(如果只照射到格子角点则不计算，同样适用于月光)，"
        "被月光照射到的雷的雷值-1，太阳和月亮的光不能照射到彼此"
    )
    tags = ["Variant", "Global", "Mine-Value", "Connectivity"]
    creation_time = "2026-12-09 02:45:55"
    lib_only = True
    author = ("饿魔茶茶", 3507742359)

    def __init__(self, board: "Board" = None, data=None) -> None:
        super().__init__(board, data)
        self._value_cache: Dict[Tuple, Dict[Cell, int]] = {}
        self.onboard_init(board)

    # ------------------------------------------------------------------
    # 命名空间 / 显示用雷值
    # ------------------------------------------------------------------
    def onboard_init(self, board: "Board" | None) -> None:
        if board is None:
            return
        board.register_type_special("S&M", self._get_type)

    def get_deps(self) -> List[str]:
        return []

    def companion_id(self) -> str:
        return "V'"

    def companion_data(self) -> str:
        return self.id

    def _mine_signature(self, board: "Board", key: str) -> Tuple:
        result = []
        for pos, t in board("always", mode="type", key=key, special="raw"):
            result.append((pos.row, pos.col, 1 if t == "F" else 0))
        return tuple(result)

    def _find_regions(
        self,
        mines: Set[Cell],
        rows: int,
        cols: int,
        placements: Sequence[frozenset[Cell]],
    ) -> List[frozenset[Cell]]:
        return [
            pl
            for pl in placements
            if pl <= mines and not (mines & _outside_neighbors(pl, rows, cols))
        ]

    def _value_map(self, board: "Board", key: str) -> Dict[Cell, int]:
        sig = (key, self._mine_signature(board, key))
        cached = self._value_cache.get(sig)
        if cached is not None:
            return cached

        rows = board.boundary(key).row + 1
        cols = board.boundary(key).col + 1
        mines: Set[Cell] = set()
        for pos, t in board("always", mode="type", key=key, special="raw"):
            if t == "F":
                mines.add((pos.row, pos.col))

        value_map: Dict[Cell, int] = {cell: 1 for cell in mines}
        suns = self._find_regions(mines, rows, cols, _sun_placements(rows, cols))
        moons = self._find_regions(mines, rows, cols, _moon_placements(rows, cols))
        if len(suns) == 1 and len(moons) == 1:
            sun = _cell_set(suns[0])
            moon = _cell_set(moons[0])
            rays = _rays_for_size(rows, cols)
            for t in mines:
                if t in sun or t in moon:
                    # 太阳/月亮自身不受光照影响
                    continue
                sun_lit = False
                for s in sun:
                    blockers = rays.get((s, t))
                    if blockers is None:
                        continue
                    if all((b not in mines) or (b in sun) for b in blockers):
                        sun_lit = True
                        break
                moon_lit = False
                for s in moon:
                    blockers = rays.get((s, t))
                    if blockers is None:
                        continue
                    if all((b not in mines) or (b in moon) for b in blockers):
                        moon_lit = True
                        break
                value_map[t] = 1 + int(sun_lit) - int(moon_lit)

        if len(self._value_cache) > 32:
            self._value_cache.clear()
        self._value_cache[sig] = value_map
        return value_map

    def _get_type(self, board: "Board", pos: "Position", *args, **kwargs):
        if board.get_type(pos, special="raw") != "F":
            return 0
        value_map = self._value_map(board, pos.board_key)
        return value_map.get((pos.row, pos.col), 1)

    # ------------------------------------------------------------------
    # CP-SAT 约束
    # ------------------------------------------------------------------
    @staticmethod
    def _isolated_var(
        model,
        mine: Dict[Cell, object],
        shape: frozenset[Cell],
        rows: int,
        cols: int,
        name: str,
    ):
        """返回 bool 变量 iso：iso <=> 形状恰好是一个孤立的四连通雷区。"""
        in_vars = [mine[cell] for cell in shape]
        out_cells = _outside_neighbors(shape, rows, cols)
        out_vars = [mine[cell] for cell in out_cells]

        all_in = model.new_bool_var(f"{name}_in")
        model.add(sum(in_vars) == len(in_vars)).only_enforce_if(all_in)
        model.add(sum(in_vars) <= len(in_vars) - 1).only_enforce_if(all_in.Not())

        all_out = model.new_bool_var(f"{name}_out")
        if out_vars:
            model.add(sum(out_vars) == 0).only_enforce_if(all_out)
            model.add(sum(out_vars) >= 1).only_enforce_if(all_out.Not())
        else:
            model.add(all_out == 1)

        iso = model.new_bool_var(f"{name}_iso")
        model.add(iso == 1).only_enforce_if([all_in, all_out])
        model.add(iso == 0).only_enforce_if(all_in.Not())
        model.add(iso == 0).only_enforce_if(all_out.Not())
        return iso

    def _make_lit(
        self,
        model,
        sw,
        iso,
        shape: frozenset,
        target: Cell,
        mine: Dict[Cell, object],
        rays: Dict,
        tag: str,
        key: str,
        index: int,
    ):
        """返回 bool 变量 lit <=> (该形状是光源) 且 (光能照射到 target)。"""
        lit = model.new_bool_var(f"lit_{tag}_{key}_{index}_{target[0]}_{target[1]}")
        sources = sorted(shape)
        sources = [cell for cell in sources if cell != target]
        if not sources:
            model.add(lit == 0).only_enforce_if(sw)
            return lit

        orv = model.new_bool_var(f"or_{tag}_{key}_{index}_{target[0]}_{target[1]}")
        or_terms = []
        for cell in sources:
            clear = model.new_bool_var(f"clear_{tag}_{key}_{index}_{cell[0]}_{cell[1]}_{target[0]}_{target[1]}")
            blockers = rays.get((cell, target))
            if blockers is None:
                model.add(clear == 0).only_enforce_if(sw)
            else:
                for blocker in blockers:
                    if blocker in shape:
                        # 发射源所在雷区本身不算阻挡
                        continue
                    model.add(clear <= mine[blocker].Not()).only_enforce_if(sw)
            model.add(orv >= clear).only_enforce_if(sw)
            or_terms.append(clear)
        if or_terms:
            model.add(orv <= sum(or_terms)).only_enforce_if(sw)
        else:
            model.add(orv == 0).only_enforce_if(sw)

        model.add(lit <= iso).only_enforce_if(sw)
        model.add(lit <= orv).only_enforce_if(sw)
        model.add(lit >= iso + orv - 1).only_enforce_if(sw)
        return lit

    def _create_key_constraints(self, board: "Board", model, sw, key: str) -> None:
        rows = board.boundary(key).row + 1
        cols = board.boundary(key).col + 1
        positions = [pos for pos in board("always", mode="position", key=key)]
        if not positions:
            return

        mine: Dict[Cell, object] = {
            (pos.row, pos.col): board.get_variable(pos, special="raw")
            for pos in positions
        }
        if not _sun_placements(rows, cols) or not _moon_placements(rows, cols):
            return

        sun_candidates: List[Tuple[frozenset[Cell], object]] = []
        for index, pl in enumerate(_sun_placements(rows, cols)):
            sun_candidates.append(
                (pl, self._isolated_var(model, mine, pl, rows, cols, f"suncell_{index}"))
            )
        moon_candidates: List[Tuple[frozenset[Cell], object]] = []
        for index, pl in enumerate(_moon_placements(rows, cols)):
            moon_candidates.append(
                (pl, self._isolated_var(model, mine, pl, rows, cols, f"moontcell_{index}"))
            )

        model.add(sum(iso for _, iso in sun_candidates) == 1).only_enforce_if(sw)
        model.add(sum(iso for _, iso in moon_candidates) == 1).only_enforce_if(sw)

        rays = _rays_for_size(rows, cols)

        for pos in positions:
            cell = (pos.row, pos.col)
            val = board.get_variable(pos, special="S&M")
            model.add(val == 0).only_enforce_if([mine[cell].Not(), sw])

            # 非雷格的雷值恒为 0，雷格才需要计算光照后的雷值
            if board.get_type(pos, special="raw") != "F":
                continue

            sun_lit = model.new_int_var(0, 1, f"sunlit_{key}_{pos.row}_{pos.col}")
            moon_lit = model.new_int_var(0, 1, f"moonlit_{key}_{pos.row}_{pos.col}")
            sun_terms = []
            moon_terms = []
            for index, (pl, iso) in enumerate(sun_candidates):
                sun_terms.append(
                    self._make_lit(model, sw, iso, pl, cell, mine, rays, "sun", key, index)
                )
            for index, (pl, iso) in enumerate(moon_candidates):
                moon_terms.append(
                    self._make_lit(model, sw, iso, pl, cell, mine, rays, "moon", key, index)
                )
            model.add(sun_lit == sum(sun_terms)).only_enforce_if(sw)
            model.add(moon_lit == sum(moon_terms)).only_enforce_if(sw)

            sun_cover = model.new_int_var(0, 1, f"suncov_{key}_{pos.row}_{pos.col}")
            model.add(
                sun_cover == sum(
                    iso for pl, iso in sun_candidates if cell in pl
                )
            ).only_enforce_if(sw)
            moon_cover = model.new_int_var(0, 1, f"moontcov_{key}_{pos.row}_{pos.col}")
            model.add(
                moon_cover == sum(
                    iso for pl, iso in moon_candidates if cell in pl
                )
            ).only_enforce_if(sw)
            covered = model.new_bool_var(f"covered_{key}_{pos.row}_{pos.col}")
            model.add(covered == sun_cover + moon_cover).only_enforce_if(sw)

            model.add(val == 1).only_enforce_if([sw, covered])
            model.add(val == 1 + sun_lit - moon_lit).only_enforce_if(
                [sw, mine[cell], covered.Not()]
            )

    def create_constraints(self, board: "Board", switch: "Switch") -> None:
        model = board.get_model()
        sw = switch.get(model, self)
        for key in board.get_interactive_keys():
            self._create_key_constraints(board, model, sw, key)
