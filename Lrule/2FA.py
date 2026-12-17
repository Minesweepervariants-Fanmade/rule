#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[2FA] 因数面积：所有四联通雷区的面积之积是题版面积的因数。
"""
from ....abs.Lrule import AbstractMinesRule
from .connect import connect


def _factorize(n: int):
    """返回 n 的质因数分解 [(p, e), ...]。"""
    factors = []
    d = 2
    while d * d <= n:
        if n % d == 0:
            e = 0
            while n % d == 0:
                n //= d
                e += 1
            factors.append((d, e))
        d += 1
    if n > 1:
        factors.append((n, 1))
    return factors


def _divisors(prime_factors):
    """由质因数分解生成所有正因数（升序）。"""
    divisors = [1]
    for p, e in prime_factors:
        divisors = [d * (p ** k) for d in divisors for k in range(e + 1)]
    return sorted(divisors)


def _valuation(n: int, p: int) -> int:
    """返回 n 中质因子 p 的指数（n >= 1）。"""
    v = 0
    while n % p == 0:
        n //= p
        v += 1
    return v


class Rule2FA(AbstractMinesRule):
    id = "2FA"
    name = "Factor Area"
    name.zh_CN = "因数面积"
    doc = "The product of the areas of all 4-connected mine regions is a factor of the board area"
    doc.zh_CN = "所有四联通雷区的面积之积是题版面积的因数"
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

            prime_factors = _factorize(board_area)
            divisors = _divisors(prime_factors)
            primes = [p for p, _ in prime_factors]
            limits = [e for _, e in prime_factors]
            # 每个可能面积 d 在各质因子上的指数
            divisor_exps = [tuple(_valuation(d, p) for p in primes) for d in divisors]

            root_vars = [model.new_bool_var(f"2FA_root_{key}_{i}") for i in range(n)]
            component_ids = connect(
                model=model,
                board=board,
                switch=s,
                component_num=None,
                connect_value=1,
                nei_value=1,
                root_vars=root_vars,
                positions_vars=positions_vars,
                special='raw',
            )

            exponent_sums = [[] for _ in primes]
            for i in range(n):
                area_i = model.new_int_var(0, n, f"2FA_area_{key}_{i}")
                contribs = []
                # 连通块编号等于根格索引，且 connect 保证 component_ids[j] <= j，
                # 所以根 i 的分量只可能包含 j >= i 的格子。
                for j in range(i, n):
                    contrib = model.new_bool_var(f"2FA_contrib_{key}_{j}_{i}")
                    model.add(contrib <= var_list[j]).only_enforce_if(s)
                    model.add(component_ids[j] == i).only_enforce_if([contrib, s])
                    model.add(component_ids[j] != i).only_enforce_if(
                        [var_list[j], contrib.Not(), s]
                    )
                    contribs.append(contrib)

                model.add(area_i == sum(contribs)).only_enforce_if(s)

                # 根格的雷区面积必须是题版面积的因数；非根格面积为 0。
                exp_vars = [
                    model.new_int_var(0, limit, f"2FA_exp_{key}_{i}_{pi}")
                    for pi, limit in enumerate(limits)
                ]
                rows = [(0, 0) + (0,) * len(primes)]
                for d, exps in zip(divisors, divisor_exps):
                    rows.append((1, d) + exps)
                model.add_allowed_assignments(
                    [root_vars[i], area_i] + exp_vars, rows
                ).only_enforce_if(s)
                for pi, exp_var in enumerate(exp_vars):
                    exponent_sums[pi].append(exp_var)

            # 所有雷区面积的乘积整除题版面积 <=> 每个质因子的总指数不超过上限
            for pi, limit in enumerate(limits):
                model.add(sum(exponent_sums[pi]) <= limit).only_enforce_if(s)
