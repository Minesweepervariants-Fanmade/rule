#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[1W1P] 数墙 + 分组：线索为三个数字，分别表示 3x3 范围内连续雷的长度为 1、2、3 的数量
（连续雷最大长度为 3），顺序打乱；三个数字之和不小于 2。

语义说明：
- 线索格（非雷格）周围 3x3 范围内的八格按顺时针首尾相接成一个环
  （与 [1W] 数墙 / [1P] 分组 相同：右、右下、下、左下、左、左上、上、右上；
  越界格视为非雷）。
- 环上的连续雷被分成若干段。线索显示三个数字，分别是对应长度为 1、2、3 的段数，
  但显示顺序是随机打乱的，玩家不知道哪个数字对应哪种长度。
- 布局约束（对所有非雷格生效）：
  1) 环上不允许出现长度 >= 4 的连续雷段（连续雷最大长度为 3）；
  2) 环上连续雷的总段数（即三个数字之和）不小于 2。
"""
from typing import List, Sequence, Tuple, cast

from minesweepervariants.abs.Rrule import AbstractClueRule, AbstractClueValue
from minesweepervariants.abs.rule import AbstractValue
from minesweepervariants.board import Board, Position, JSONObject
from minesweepervariants.impl.summon.solver import Switch
from minesweepervariants.json_object import deep_unwrap
from minesweepervariants.utils.tool import get_logger, get_random
from minesweepervariants.utils.value_template import (
    MultiIntValue,
    Template,
    is_value_template,
)


def ring_positions(pos: Position) -> List[Position]:
    """3x3 范围内周围八格，从右开始顺时针（与 1W/1P 一致）。"""
    return [
        pos.right(), pos.right().down(),
        pos.down(), pos.left().down(),
        pos.left(), pos.left().up(),
        pos.up(), pos.right().up(),
    ]


def ring_bits(types: Sequence[object]) -> List[int]:
    """把 8 邻类型转为 0/1；越界或非雷视为 0。"""
    return [1 if t == "F" else 0 for t in types]


def ring_runs(bits: Sequence[int]) -> List[int]:
    """环形连续雷段长度列表（全雷时为 [8]）。"""
    if len(bits) == 0:
        return []
    if all(bits):
        return [len(bits)]
    start = bits.index(0)
    ordered = list(bits[start:]) + list(bits[:start])
    runs: List[int] = []
    cur = 0
    for b in ordered:
        if b:
            cur += 1
        elif cur:
            runs.append(cur)
            cur = 0
    if cur:
        runs.append(cur)
    return runs


def run_counts(runs: Sequence[int]) -> Tuple[int, int, int]:
    """返回 (长度为1的段数, 长度为2的段数, 长度为3的段数)。"""
    return (
        sum(1 for r in runs if r == 1),
        sum(1 for r in runs if r == 2),
        sum(1 for r in runs if r == 3),
    )


class Rule1W1P(AbstractClueRule):
    id = "1W1P"
    name = "Wall + Partition"
    name.zh_CN = "数墙 + 分组"
    doc = (
        "Clue shows three numbers: the counts of continuous mine segments of "
        "lengths 1, 2 and 3 in the 3x3 area (maximum continuous mine length is 3), "
        "in scrambled order; the sum of the numbers is at least 2"
    )
    doc.zh_CN = (
        "线索为三个数字，分别表示3x3范围内连续雷的长度为1，2，3(连续雷最大长度为3)，"
        "顺序打乱，数字的和不小于2"
    )
    tags = ["Local", "Number Clue", "Creative"]
    creation_time = "2026-12-16"
    author = ("饿魔茶茶", 3507742359)

    def fill(self, board: 'Board') -> 'Board':
        logger = get_logger()
        rand = get_random()
        for pos, _ in board("N"):
            types = board.batch(ring_positions(pos), mode="type", special='raw')
            runs = ring_runs(ring_bits(types))
            counts = run_counts(runs)
            if any(r > 3 for r in runs) or sum(counts) < 2:
                logger.warning(
                    f"[1W1P] {pos} 的 3x3 范围不满足规则约束: runs={runs}"
                )
            values = list(counts)
            rand.shuffle(values)
            obj = Value1W1P(pos, values)
            board.set_value(pos, obj)
            logger.debug(f"[1W1P] set {obj} to {pos}")
        return board

    def create_constraints(self, board: 'Board', switch: Switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        for key in board.get_interactive_keys():
            for pos, _ in board(key=key):
                mine = board.get_variable(pos, special='raw')
                ring = ring_positions(pos)
                ring_vars = board.batch(ring, mode="variable", special='raw')
                cond = [mine.Not(), s]

                # 1) 连续雷最大长度为 3：环上任意 4 连窗口内雷数 <= 3
                #    含越界格的窗口不可能出现 4 连雷（越界视为非雷），跳过。
                for start in range(8):
                    win = [ring_vars[(start + k) % 8] for k in range(4)]
                    if any(v is None for v in win):
                        continue
                    model.add(sum(win) <= 3).only_enforce_if(cond)

                # 2) 段数 >= 2：环形段起点计数 >= 2
                starts: List[object] = []
                for i in range(8):
                    cur = ring_vars[i]
                    prev = ring_vars[(i - 1) % 8]
                    if cur is None:
                        continue
                    if prev is None:
                        # 前驱越界 = 非雷，cur 自身即段起点
                        starts.append(cur)
                    else:
                        t = model.new_bool_var(
                            f"1W1P_start_{key}_{pos.col}_{pos.row}_{i}"
                        )
                        model.add(t == 1).only_enforce_if([cur, prev.Not()])
                        model.add(t == 0).only_enforce_if(cur.Not())
                        model.add(t == 0).only_enforce_if(prev)
                        starts.append(t)
                model.add(sum(starts) >= 2).only_enforce_if(cond)


class Value1W1P(AbstractClueValue):
    id = Rule1W1P.id

    def __init__(self, pos: 'Position', value: Sequence[int], *args: object, **kwargs: object):
        super().__init__(pos, *args, **kwargs)
        self.value: MultiIntValue = MultiIntValue(list(value))
        self.pos = pos

    @classmethod
    def from_json(cls, pos: 'Position', data: 'JSONObject') -> 'AbstractValue':
        _data = deep_unwrap(data)

        if not is_value_template(_data):
            raise TypeError("value is not template")

        template_data = cast(Template, _data)
        value = MultiIntValue.try_from(template_data)

        if value is None:
            raise ValueError("value is empty")

        return cls(pos, value.value)

    def high_light(self, board: 'Board') -> List['Position']:
        return self.pos.neighbors(2)

    def create_constraints(self, board: 'Board', switch: Switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        ring_vars = board.batch(ring_positions(self.pos), mode="variable", special='raw')
        target = sorted(int(v) for v in self.value.value)

        # 枚举 8 邻所有合法布局（越界格固定为非雷），筛选与线索一致者：
        #   连续雷最大长度 <= 3 且 (长度1段数, 长度2段数, 长度3段数) 的多重集 == 线索三数
        allowed: List[List[int]] = []
        for mask in range(256):
            bits = [(mask >> i) & 1 for i in range(8)]
            if any(bits[i] and ring_vars[i] is None for i in range(8)):
                continue
            runs = ring_runs(bits)
            if any(r > 3 for r in runs):
                continue
            if sorted(run_counts(runs)) != target:
                continue
            allowed.append(bits)

        present = [(i, v) for i, v in enumerate(ring_vars) if v is not None]
        if not present:
            return
        if not allowed:
            model.add(0 == 1).only_enforce_if(s)
            return
        model.add_allowed_assignments(
            [v for _, v in present],
            [[bits[i] for i, _ in present] for bits in allowed],
        ).only_enforce_if(s)
