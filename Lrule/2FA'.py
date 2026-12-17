#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[2FA'] 因数分区面积：所有四联通区域的面积都是题版面积的因数。
"""
from ....abs.Lrule import AbstractMinesRule
from .connect import connect


def _divisors(n: int):
    """返回 n 的所有正因数（升序）。"""
    small = []
    large = []
    d = 1
    while d * d <= n:
        if n % d == 0:
            small.append(d)
            if d * d != n:
                large.append(n // d)
        d += 1
    return small + large[::-1]


class Rule2FAp(AbstractMinesRule):
    id = "2FA'"
    name = "Factor Partition Area"
    name.zh_CN = "因数分区面积"
    doc = "The area of every 4-connected region (mines or non-mines) is a factor of the board area"
    doc.zh_CN = "所有四联通区域的面积都是题版面积的因数"
    tags = ["Creative", "Global", "Connectivity"]
    creation_time = "2026-12-17"
    author = ("NT", 2201963934)

    def create_constraints(self, board, switch):
        model = board.get_model()
        s = switch.get(model, self)

        for key in board.get_interactive_keys():
            positions_vars = [
                (pos, board.get_variable(pos, special='raw'))
                for pos, _ in board(key=key, mode='variable', special='raw')
            ]
            positions_vars = [(pos, var) for pos, var in positions_vars if var is not None]
            if not positions_vars:
                continue

            pos_list, var_list = zip(*positions_vars)
            n = len(pos_list)
            # 题版面积为当前交互题板的实际有效格数（掩码/洞格不计入）
            board_area = n
            divisors = _divisors(board_area)
            allowed_area_rows = [(0, 0)] + [(1, d) for d in divisors]

            # 分别对雷区（connect_value=1）与非雷区（connect_value=0）建立四连通分量
            for suffix, connect_value in (("mine", 1), ("empty", 0)):
                root_vars = [
                    model.new_bool_var(f"2FAp_{suffix}_root_{key}_{i}")
                    for i in range(n)
                ]
                component_ids = connect(
                    model=model,
                    board=board,
                    switch=s,
                    component_num=None,
                    connect_value=connect_value,
                    nei_value=1,
                    root_vars=root_vars,
                    positions_vars=positions_vars,
                    special='raw',
                )

                for i in range(n):
                    area_i = model.new_int_var(
                        0, n, f"2FAp_{suffix}_area_{key}_{i}"
                    )
                    contribs = []
                    # connect 保证 component_ids[j] <= j，根 i 的分量只可能含 j >= i
                    for j in range(i, n):
                        is_active = (
                            var_list[j]
                            if connect_value == 1
                            else var_list[j].Not()
                        )
                        contrib = model.new_bool_var(
                            f"2FAp_{suffix}_contrib_{key}_{j}_{i}"
                        )
                        if connect_value == 1:
                            model.add(contrib <= var_list[j]).only_enforce_if(s)
                        else:
                            model.add(
                                contrib + var_list[j] <= 1
                            ).only_enforce_if(s)
                        model.add(component_ids[j] == i).only_enforce_if(
                            [contrib, s]
                        )
                        model.add(component_ids[j] != i).only_enforce_if(
                            [is_active, contrib.Not(), s]
                        )
                        contribs.append(contrib)

                    model.add(area_i == sum(contribs)).only_enforce_if(s)

                    # 根格的区域面积必须是题版面积的因数；非根格面积为 0。
                    model.add_allowed_assignments(
                        [root_vars[i], area_i], allowed_area_rows
                    ).only_enforce_if(s)
