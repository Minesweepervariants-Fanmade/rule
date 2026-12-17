#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[NE''] 互异分区：所有四联通区域面积不同。
"""
from ....abs.Lrule import AbstractMinesRule
from .connect import connect


class RuleNEpp(AbstractMinesRule):
    id = "NE''"
    name = "Distinct Partitions"
    name.zh_CN = "互异分区"
    doc = "All 4-connected regions (mine or non-mine) have distinct areas"
    doc.zh_CN = "所有四联通区域面积不同"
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

            # 分别对雷区（connect_value=1）与非雷区（connect_value=0）建立四连通分量；
            # 两类区域共 2n 个潜在根格，各自拥有唯一负值占位，根格则取区域面积，
            # 从而用 all_different 精确表达“所有根格的区域面积互不相同”。
            key_vars = []
            for color_index, (suffix, connect_value) in enumerate(
                (("mine", 1), ("empty", 0))
            ):
                root_vars = [
                    model.new_bool_var(f"NEpp_{suffix}_root_{key}_{i}")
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
                        0, n, f"NEpp_{suffix}_area_{key}_{i}"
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
                            f"NEpp_{suffix}_contrib_{key}_{j}_{i}"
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

                    # 根格记录区域面积（正值），非根格记录互不相同的负值占位。
                    placeholder = -(color_index * n + i + 1)
                    region_key = model.new_int_var(
                        -2 * n, n, f"NEpp_{suffix}_key_{key}_{i}"
                    )
                    model.add(region_key == area_i).only_enforce_if([root_vars[i], s])
                    model.add(
                        region_key == placeholder
                    ).only_enforce_if([root_vars[i].Not(), s])
                    key_vars.append(region_key)

            model.add_all_different(key_vars).only_enforce_if(s)
