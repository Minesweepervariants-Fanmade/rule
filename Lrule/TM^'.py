#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[TM^'] 金字塔雷区：所有四连通的雷格区域组成1×1单格或实心金字塔形（可旋转，底边为横向或纵向）。
"""
from ....abs.Lrule import AbstractMinesRule


def _rotate_cells(cells):
    """将一组格坐标顺时针旋转 90 度。"""
    return {(-dy, dx) for dx, dy in cells}


def _pyramid_orientations(height):
    """返回高度为 height 的实心金字塔的全部旋转形态（相对坐标）。"""
    base = {
        (dx, dy)
        for dy in range(height)
        for dx in range(-dy, dy + 1)
    }
    orientations = []
    seen = set()
    cur = base
    for _ in range(4):
        key = frozenset(cur)
        if key not in seen:
            seen.add(key)
            orientations.append(cur)
        cur = _rotate_cells(cur)
    return orientations


def _generate_placements(cells):
    """在合法格集合 cells 内枚举全部合法区域形状（单格或金字塔）。"""
    cells = set(cells)
    placements = {frozenset((cell,)) for cell in cells}

    height = 2
    while True:
        added = False
        for orientation in _pyramid_orientations(height):
            for ax, ay in cells:
                shape = frozenset(
                    (ax + dx, ay + dy) for dx, dy in orientation
                )
                if shape <= cells:
                    if shape not in placements:
                        placements.add(shape)
                        added = True
        if not added:
            # 若高度 h 的形态放不下，更高层数（同顶点包含高度 h-1 的子金字塔）
            # 也不可能放下，可以直接结束。
            break
        height += 1

    return sorted(placements, key=lambda p: (len(p), sorted(p)))


class RuleTMp(AbstractMinesRule):
    id = "TM^'"
    name = "Pyramid Regions"
    name.zh_CN = "金字塔雷区"
    doc = (
        "Every 4-connected mine region is either a 1x1 single cell or a solid "
        "pyramid shape (layer widths 1, 3, 5, ..., rotatable, base horizontal or vertical)"
    )
    doc.zh_CN = (
        "所有四连通的雷格区域组成1×1单格或实心金字塔形"
        "（可旋转，底边为横向或纵向）"
    )
    tags = ["Creative", "Global", "Connectivity"]
    creation_time = "2026-03-01"
    author = ("波常未来", 81500378)

    def create_constraints(self, board, switch):
        model = board.get_model()
        s = switch.get(model, self)

        for key in board.get_interactive_keys():
            positions_vars = [
                (pos, board.get_variable(pos, special='raw'))
                for pos, _ in board(key=key, mode='variable', special='raw')
            ]
            positions_vars = [
                (pos, var) for pos, var in positions_vars if var is not None
            ]
            if not positions_vars:
                continue

            cell_vars = {
                (pos.col, pos.row): var for pos, var in positions_vars
            }
            cells = set(cell_vars)
            placements = _generate_placements(cells)

            place_vars = [
                model.new_bool_var(f"TMp_sel_{key}_{i}")
                for i in range(len(placements))
            ]

            # 每个雷格恰好属于一个被选中的合法区域，非雷格不属于任何区域。
            for cell, var in cell_vars.items():
                covering = [
                    place_vars[i]
                    for i, shape in enumerate(placements)
                    if cell in shape
                ]
                model.add(var == sum(covering)).only_enforce_if(s)

            # 四连通相邻的两个雷格必须属于同一个区域，
            # 因此相邻格不能分别落在两个不同（或只覆盖其一的）区域里。
            for (cx, cy), var in cell_vars.items():
                neighbors = [
                    (cx + 1, cy),
                    (cx, cy + 1),
                ]
                for nb in neighbors:
                    if nb not in cell_vars:
                        continue
                    nb_var = cell_vars[nb]
                    u_cell = (cx, cy)
                    v_cell = nb
                    for u, v, u_var, v_var in (
                        (u_cell, v_cell, var, nb_var),
                        (v_cell, u_cell, nb_var, var),
                    ):
                        exclusive = [
                            place_vars[i]
                            for i, shape in enumerate(placements)
                            if u in shape and v not in shape
                        ]
                        if exclusive:
                            model.add(
                                sum(exclusive) + v_var <= 1
                            ).only_enforce_if(s)
