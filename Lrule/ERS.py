#!/usr/bin/env python3
# -*- coding:utf-8 -*-




"""
[ERS] 流星雨 (Meteor Shower)
每行每列有且仅有一个特殊的非雷格子（副版标记同2L）。
该格线索满足其其他规则（如V：八邻雷数），同时表示该格在正左下方或正右下方
能看见的非雷格数量（计算时包括自身），遇到雷和边界会阻挡视野。
所有特殊格子的视野方向全局统一（生成时默认固定为右下）。
"""

from ....abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board, Size
from ....utils.impl_obj import VALUE_CIRCLE, VALUE_CROSS


NAME_ERS = "ERS"


class RuleERS(AbstractMinesRule):
    """[ERS] 流星雨"""

    id = "ERS"
    name = "Meteor Shower"
    name.zh_CN = "流星雨"
    doc = (
        "Each row and column has exactly one special non-mine cell (marked on a vice board like 2L). For that special cell, its clue also equals the number of non-mine cells visible in a globally unified diagonal direction (lower-right or lower-left), including itself; mines and the board boundary block the view. Generation uses a fixed global direction by default."
    )
    doc.zh_CN = (
        "每行每列有且仅有一个特殊的非雷格子（副版标记同2L）。该特殊格必须为非雷，且其线索在满足该格其他规则的同时，还表示该格在全局统一的正左下方或正右下方能看见的非雷格数量（计算时包括自身），遇到雷和边界会阻挡视野；生成时方向固定。"
    )
    author = ("饿魔茶茶", 3507742359)
    tags = ["Variant", "Local", "Number Clue"]
    creation_time = "2026-12-10"

    def __init__(self, board: "Board" = None, data=None) -> None:
        super().__init__(board, data)
        if data is None or str(data).strip() == "":
            direction = "RD"
        else:
            direction = str(data).upper().strip()
        if direction not in ("RD", "LD", "ANY"):
            raise ValueError("[ERS] data must be RD, LD, or ANY")
        self.direction = direction
        if board is None:
            return
        bound = board.boundary()
        if bound.x != bound.y:
            raise ValueError("[ERS] requires a square board")
        for key in board.get_interactive_keys():
            _bound = board.boundary(key)
            if (_bound.x != bound.x and _bound.y != bound.y):
                raise ValueError("[ERS] requires all interactive boards to have the same size")
        board.generate_board(NAME_ERS, Size(bound.x + 1, bound.y + 1))

    def _direction_choices(self):
        if self.direction == "RD":
            return [(1, 1)]
        if self.direction == "LD":
            return [(-1, 1)]
        return [(1, 1), (-1, 1)]

    def _view_count_expr(self, board: 'Board', pos, dx: int, dy: int):
        """Linear expression for visible non-mine count along (dx,dy) from pos, including self.
        Counts consecutive non-mine cells from pos; stops at mine or boundary."""
        model = board.get_model()
        terms = []
        cur = pos.clone()
        prefix_clear = None
        while board.in_bounds(cur):
            var = board.get_variable(cur)
            if prefix_clear is None:
                terms.append(var.Not())
                prefix_clear = var.Not()
            else:
                vis = model.new_bool_var(f"ERS_vis_{pos.x}_{pos.y}_{cur.x}_{cur.y}_{dx}_{dy}")
                model.add_bool_and([prefix_clear, var.Not()]).only_enforce_if(vis)
                model.add_bool_or([prefix_clear.Not(), var]).only_enforce_if(vis.Not())
                terms.append(vis)
                next_prefix = model.new_bool_var(f"ERS_pre_{pos.x}_{pos.y}_{cur.x}_{cur.y}_{dx}_{dy}")
                model.add_bool_and([prefix_clear, var.Not()]).only_enforce_if(next_prefix)
                model.add_bool_or([prefix_clear.Not(), var]).only_enforce_if(next_prefix.Not())
                prefix_clear = next_prefix
            cur = cur.shift(dx, dy)
        return sum(terms)

    def create_constraints(self, board: 'Board', switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        bound = board.boundary()
        n = bound.x + 1
        m = bound.y + 1
        if n != m:
            raise ValueError("[ERS] requires a square board")

        markers = {}
        for x in range(n):
            for y in range(m):
                p = board.get_pos(x, y, NAME_ERS)
                if p is None:
                    continue
                markers[(x, y)] = board.get_variable(p)

        for x in range(n):
            row_vars = [markers[(x, y)] for y in range(m) if (x, y) in markers]
            if row_vars:
                model.add(sum(row_vars) == 1).only_enforce_if(s)
        for y in range(m):
            col_vars = [markers[(x, y)] for x in range(n) if (x, y) in markers]
            if col_vars:
                model.add(sum(col_vars) == 1).only_enforce_if(s)

        for key in board.get_interactive_keys():
            for x in range(n):
                for y in range(m):
                    pos = board.get_pos(x, y, key)
                    mark = markers.get((x, y))
                    if pos is None or mark is None:
                        continue
                    mine = board.get_variable(pos)
                    model.add(mine == 0).only_enforce_if([s, mark])

        choices = self._direction_choices()
        dir_vars = []
        for i, (dx, dy) in enumerate(choices):
            dv = model.new_bool_var(f"ERS_dir_{i}_{dx}_{dy}")
            dir_vars.append((dv, dx, dy))
        if len(dir_vars) == 1:
            model.add(dir_vars[0][0] == 1).only_enforce_if(s)
        else:
            model.add(sum(dv for dv, _, _ in dir_vars) == 1).only_enforce_if(s)

        for key in board.get_interactive_keys():
            for x in range(n):
                for y in range(m):
                    pos = board.get_pos(x, y, key)
                    mark = markers.get((x, y))
                    if pos is None or mark is None:
                        continue
                    neighbors = board.batch(pos.neighbors(2), mode="variable", drop_none=True)
                    v_sum = sum(neighbors)
                    for dv, dx, dy in dir_vars:
                        vis_count = self._view_count_expr(board, pos, dx, dy)
                        model.add(v_sum == vis_count).only_enforce_if([s, mark, dv])

    def init_board(self, board: 'Board') -> None:
        pass

    def init_clear(self, board: 'Board', vice_board: bool) -> None:
        bound = board.boundary()
        for x in range(bound.x + 1):
            for y in range(bound.y + 1):
                pos = board.get_pos(x, y, NAME_ERS)
                if pos is None:
                    continue
                if board.get_value(pos) is None:
                    board.set_value(pos, VALUE_CROSS)
