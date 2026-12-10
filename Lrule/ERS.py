#!/usr/bin/env python3
# -*- coding:utf-8 -*-
#
# @Time    : 2026/12/10
# @Author  : 饿魔茶茶 (3507742359)
# @FileName: ERS.py
"""
[ERS] 流星雨 (Meteor Shower)
ERS:X，X 为右线规则名称（例如 1E）。可附加任意右线规则 X。
每行每列有且仅有一个特殊的非雷格子（副版标记同 2L，但出题时副版不给出标记，需自行判断）。
该特殊格必须为非雷，且其线索在满足该格其他规则 X 的同时，还表示该格在全局统一的
正左下方或正右下方能看见的非雷格数量（计算时包括自身），遇到雷和边界会阻挡视野；
所有特殊格子的方向一致，方向需自行确认。
"""

from ....abs.Lrule import AbstractMinesRule
from minesweepervariants.board import Board, Size


NAME_ERS = "ERS"


class RuleERS(AbstractMinesRule):
    """[ERS] 流星雨"""

    id = "ERS"
    name = "Meteor Shower"
    name.zh_CN = "流星雨"
    doc = (
        "ERS:X, where X is a right-line rule name. Each row and column has exactly one special non-mine cell "
        "(the vice board is marked like 2L, but the marks are withheld in the puzzle and must be deduced). "
        "For that special cell, its clue must satisfy rule X and also equal the number of non-mine cells visible "
        "in a globally unified diagonal direction (lower-right or lower-left), including itself; mines and the board "
        "boundary block the view. The direction is the same for every special cell and must be deduced by the solver."
    )
    doc.zh_CN = (
        "ERS:X，X为规则名称，可附加任意右线规则。每行每列有且仅有一个特殊的非雷格子（副版标记同2L，"
        "但出题时副版不给出标记，需自行判断）。该特殊格必须为非雷，且其线索在满足该格其他规则的同时，"
        "还表示该格在全局统一的正左下方或正右下方能看见的非雷格数量（计算时包括自身），"
        "遇到雷和边界会阻挡视野；所有特殊格子的方向一致，方向需自行确认。"
    )
    author = ("饿魔茶茶", 3507742359)
    tags = ["Variant", "Local", "Number Clue", "Cryptic"]
    creation_time = "2026-12-10"

    def __init__(self, board: "Board" = None, data=None) -> None:
        super().__init__(board, data)
        raw = "V" if data is None or str(data).strip() == "" else str(data).strip()
        # 兼容旧格式 RD/LD/ANY：视为默认附加 V
        if raw.upper() in ("RD", "LD", "ANY"):
            raw = "V"
        self.rule_name = raw
        rule_id, _sep, rule_data = raw.partition(":")
        self.rule_id = rule_id
        self.rule_data = rule_data if _sep else None
        if board is None:
            return
        bound = board.boundary()
        if bound.x != bound.y:
            raise ValueError("[ERS] requires a square board")
        for key in board.get_interactive_keys():
            _bound = board.boundary(key)
            if (_bound.x != bound.x or _bound.y != bound.y):
                raise ValueError("[ERS] requires all interactive boards to have the same size")
        board.generate_board(NAME_ERS, Size(bound.x + 1, bound.y + 1))

    def _view_count_expr(self, board: "Board", pos, dx: int, dy: int):
        """沿 (dx,dy) 的可视非雷数量线性表达式（含自身），遇雷/边界停止。"""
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

    def _x_value_expr(self, board: "Board", pos):
        """附加规则 X 的线索值表达式（用于约束阶段）。支持 V/1E 符号化；其他规则在有线索对象时用数值。"""
        rid = (self.rule_id or "V").upper()
        model = board.get_model()
        if rid in ("V", ""):
            neighbors = board.batch(pos.neighbors(2), mode="variable", drop_none=True)
            return sum(neighbors)
        if rid == "1E" or rid == "E":
            # 1E: 四方向可见非雷数（含自身），雷阻挡
            terms = []
            self_var = board.get_variable(pos)
            terms.append(self_var.Not())
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                cur = pos.shift(dx, dy)
                prefix_clear = self_var.Not()
                while board.in_bounds(cur):
                    var = board.get_variable(cur)
                    vis = model.new_bool_var(f"ERS_1E_{pos.x}_{pos.y}_{cur.x}_{cur.y}_{dx}_{dy}")
                    model.add_bool_and([prefix_clear, var.Not()]).only_enforce_if(vis)
                    model.add_bool_or([prefix_clear.Not(), var]).only_enforce_if(vis.Not())
                    terms.append(vis)
                    next_prefix = model.new_bool_var(f"ERS_1Epre_{pos.x}_{pos.y}_{cur.x}_{cur.y}_{dx}_{dy}")
                    model.add_bool_and([prefix_clear, var.Not()]).only_enforce_if(next_prefix)
                    model.add_bool_or([prefix_clear.Not(), var]).only_enforce_if(next_prefix.Not())
                    prefix_clear = next_prefix
                    cur = cur.shift(dx, dy)
            return sum(terms)
        # 通用后备：若线索对象已存在且可取数值，返回常量；否则无符号化表达
        obj = board.get_value(pos)
        if obj is not None:
            if hasattr(obj, "count") and isinstance(getattr(obj, "count"), int):
                return obj.count
            if hasattr(obj, "value") and hasattr(getattr(obj, "value"), "value") and isinstance(obj.value.value, int):
                return obj.value.value
        return None

    def create_constraints(self, board: "Board", switch) -> None:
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

        # 每行每列恰一个特殊格
        for x in range(n):
            row_vars = [markers[(x, y)] for y in range(m) if (x, y) in markers]
            if row_vars:
                model.add(sum(row_vars) == 1).only_enforce_if(s)
        for y in range(m):
            col_vars = [markers[(x, y)] for x in range(n) if (x, y) in markers]
            if col_vars:
                model.add(sum(col_vars) == 1).only_enforce_if(s)

        # 特殊格必须非雷
        for key in board.get_interactive_keys():
            for x in range(n):
                for y in range(m):
                    pos = board.get_pos(x, y, key)
                    mark = markers.get((x, y))
                    if pos is None or mark is None:
                        continue
                    mine = board.get_variable(pos)
                    model.add(mine == 0).only_enforce_if([s, mark])

        # 全局统一方向（求解者自行确认）
        dir_rd = model.new_bool_var("ERS_dir_RD")
        dir_ld = model.new_bool_var("ERS_dir_LD")
        model.add(sum([dir_rd, dir_ld]) == 1).only_enforce_if(s)

        # 对特殊格：X线索值 == 所选方向的可视非雷数
        for key in board.get_interactive_keys():
            for x in range(n):
                for y in range(m):
                    pos = board.get_pos(x, y, key)
                    mark = markers.get((x, y))
                    if pos is None or mark is None:
                        continue
                    x_expr = self._x_value_expr(board, pos)
                    vis_rd = self._view_count_expr(board, pos, 1, 1)
                    vis_ld = self._view_count_expr(board, pos, -1, 1)
                    if x_expr is None:
                        # 未知规则且无现成线索对象：无法在 pre-fill 阶段符号化绑定
                        continue
                    model.add(vis_rd == x_expr).only_enforce_if([s, mark, dir_rd])
                    model.add(vis_ld == x_expr).only_enforce_if([s, mark, dir_ld])

    def init_clear(self, board: "Board", vice_board: bool) -> None:
        for pos, _ in board("F" if vice_board else "CF", key=NAME_ERS):
            board.set_value(pos, None)
