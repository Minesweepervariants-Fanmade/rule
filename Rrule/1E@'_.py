#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[1E@'/] 遮挡: 1E@'/:X 把 X 线索改造成"被雷完整挡住的格子视为非雷"的版本。

对每个线索格 p，视野定义与 [1E@'] 完全一致：一个格子的四个角点必须都能从 p
沿直线看到（途中不被雷阻挡），该格子才算"完整看见"。只有四个角点全部被雷
挡住时，该格子才算"被完整挡住"；只要还有任意一个角点可见，就仍然按原本的
雷状态参与计算。在本规则中，对线索 p 的计算而言，被完整挡住的格子视为非雷
（即使它在答案中其实是雷）。不同线索格之间彼此独立。

注意"有一点可见"与"被挡住一点"不同：前者是至少一个角点仍可见，此时保持
原雷状态；后者是至少一个角点被挡，并不足以把该格视为非雷。另外，判断某个
雷是否被挡住时不计入它自身——自己不能遮挡自己。

当两颗雷斜向相邻（"两雷夹角"）、共同占用一个格点时，该格点被视为完全封死：
视线不能穿过这个角看到它后面的格子。因此某个角点除了被"射线上的雷"挡住外，
还可能被射线途经的这种封死格点挡住。

线索的展示与约束都使用 X 规则在这份"逐线索独立遮挡后的雷型"下的线索值。
与 [F/] 一样，支持任意右线线索：保存的是 X 线索对象的完整数据，而不是只保存
一个数字。

作者:NT (2201963934)
最后编辑时间:2026-12-02 20:49:44
"""

from __future__ import annotations

import importlib
from fractions import Fraction
from functools import cache
from typing import Any, Iterator, cast

from ortools.sat.python.cp_model import IntVar

from minesweepervariants.abs.Rrule import AbstractClueRule, AbstractClueValue
from minesweepervariants.board import Board, Position, JSONObject
from minesweepervariants.immutable_dict import ImmutableDict
from minesweepervariants.impl.summon.solver import Switch
from minesweepervariants.json_object import deep_unwrap, deep_wrap
from minesweepervariants.utils.value_template import (
    SingleIntValue,
    Template,
    ValueTemplate,
    is_value_template,
)

# 复用 [1E@'] 的视野几何：射线落点与单雷阻挡集合。
_eyesight = importlib.import_module(
    "minesweepervariants.impl.rule.Rrule.1E@'"
)
_ray_blockers = _eyesight._ray_blockers
_corner_points = _eyesight._corner_points

_DEFAULT_VALUE_DATA: dict[str, Any] = {
    "type": "value",
    "data": 0,
    "_SingleValue": True,
    "_SingleNumberValue": True,
    "_SingleIntValue": True,
}


def _parse_rule_data(rule: str) -> tuple[str, str | None]:
    """把 "X" 或 "X:data" 拆成规则 ID 与 data。"""
    from minesweepervariants.impl.summon.summon import CONFIG

    parts = rule.split(CONFIG["delimiter"], 1)
    return parts[0], (parts[1] if len(parts) == 2 else None)


def _freeze_json(data: Any) -> Any:
    """把 JSONObject 归一化成可哈希/可序列化的纯 dict/list/scalar。"""
    if isinstance(data, ImmutableDict):
        data = dict(data)
    return deep_unwrap(deep_wrap(data))


@cache
def _corner_blocker_sets(
    rows: int,
    cols: int,
    clue_row: int,
    clue_col: int,
    target_row: int,
    target_col: int,
) -> tuple[frozenset[tuple[int, int]], ...]:
    """返回 target 四个角点各自对应的单雷阻挡集合。

    一个格子被"完整看见"，当且仅当它的四个角点都能从 clue 看到（1E@' 的
    定义）；只有当四个角点全部被挡住时，该格子才算"被完整挡住"。
    对每个角点，`_ray_blockers` 给出"只要其中任一格是雷就会挡住该角点"的集合。

    注意必须排除 target 自身：格子自己的雷会挡住它最远角的射线，但"自己挡住
    自己"不应算作遮挡。排除后，雷的可见性只由其他雷决定。
    """
    result: list[frozenset[tuple[int, int]]] = []
    for point_row, point_col in _corner_points(target_row, target_col):
        blockers = set(
            _ray_blockers(
                rows, cols,
                clue_row, clue_col,
                point_row, point_col,
            )
        )
        blockers.discard((target_row, target_col))
        result.append(frozenset(blockers))
    return tuple(result)


@cache
def _ray_grid_points(
    rows: int,
    cols: int,
    clue_row: int,
    clue_col: int,
    point_row: int,
    point_col: int,
) -> tuple[tuple[int, int], ...]:
    """返回线索中心到格点 (point_row, point_col) 的射线经过的整数格点。

    包含终点本身。只有斜率为 0/±1（在格点坐标下）的射线才会途经中间格点。
    线索中心位于半整数坐标，用二倍坐标做精确有理数运算。
    """
    den_row = 2 * point_row - 2 * clue_row - 1
    den_col = 2 * point_col - 2 * clue_col - 1
    result: list[tuple[int, int]] = []
    for grid_row in range(rows + 1):
        ratio = Fraction(
            2 * grid_row - 2 * clue_row - 1,
            den_row,
        )
        if not (0 <= ratio <= 1):
            continue
        col_frac = Fraction(2 * clue_col + 1, 2) + ratio * Fraction(den_col, 2)
        if col_frac.denominator != 1:
            continue
        grid_col = col_frac.numerator
        if 0 <= grid_col <= cols:
            result.append((grid_row, grid_col))
    return tuple(result)


@cache
def _sealed_diagonal_pairs(
    rows: int,
    cols: int,
    point_row: int,
    point_col: int,
    excluded_row: int,
    excluded_col: int,
) -> tuple[tuple[tuple[int, int], tuple[int, int]], ...]:
    """返回格点四周两对斜向相邻的格子；含被排除格的那对不可用。

    两颗雷斜向相邻（两雷夹角）时该格点被完全封死，视线不能穿过。
    被检查的目标雷自身不参与封死（自己不能遮挡自己）。
    """

    def valid(cell: tuple[int, int]) -> bool:
        row, col = cell
        return (
            0 <= row < rows
            and 0 <= col < cols
            and cell != (excluded_row, excluded_col)
        )

    upper_left = (point_row - 1, point_col - 1)
    upper_right = (point_row - 1, point_col)
    lower_left = (point_row, point_col - 1)
    lower_right = (point_row, point_col)
    pairs: list[tuple[tuple[int, int], tuple[int, int]]] = []
    if valid(upper_left) and valid(lower_right):
        pairs.append((upper_left, lower_right))
    if valid(upper_right) and valid(lower_left):
        pairs.append((upper_right, lower_left))
    return tuple(pairs)


def _corner_is_blocked(
    board: Board,
    board_key: str,
    rows: int,
    cols: int,
    clue_row: int,
    clue_col: int,
    target_row: int,
    target_col: int,
    corner_index: int,
) -> bool:
    """判断 target 的第 corner_index 个角点是否被挡住。"""
    corner_row, corner_col = _corner_points(target_row, target_col)[corner_index]
    blocker_sets = _corner_blocker_sets(
        rows, cols, clue_row, clue_col, target_row, target_col,
    )
    if any(
        (blocker := board.get_pos(row, col, board_key)) is not None
        and board.get_type(blocker, special="raw") == "F"
        for row, col in blocker_sets[corner_index]
    ):
        return True

    # 射线途经的格点若被两颗斜向相邻的雷封死，视线也不能穿过。
    for grid_row, grid_col in _ray_grid_points(
        rows, cols, clue_row, clue_col, corner_row, corner_col,
    ):
        for first, second in _sealed_diagonal_pairs(
            rows, cols, grid_row, grid_col, target_row, target_col,
        ):
            a = board.get_pos(first[0], first[1], board_key)
            b = board.get_pos(second[0], second[1], board_key)
            if (
                a is not None
                and b is not None
                and board.get_type(a, special="raw") == "F"
                and board.get_type(b, special="raw") == "F"
            ):
                return True
    return False


def _is_fully_occluded(
    board: Board,
    clue: Position,
    target: Position,
) -> bool:
    """在答案题板上判断 target 是否被其他雷完整挡住（四个角点全被挡）。

    只有雷才谈得上"被遮挡后视为非雷"，因此非雷格一律返回 False。
    """
    if board.get_type(target, special="raw") != "F":
        return False

    board_key = clue.board_key
    size = board.get_config(board_key, "size")
    rows, cols = size.rows, size.cols
    return all(
        _corner_is_blocked(
            board, board_key, rows, cols,
            clue.row, clue.col, target.row, target.col, index,
        )
        for index in range(4)
    )


def _occlude_hidden_mines(board: Board, clue: Position) -> None:
    """就地删除 board 中相对 clue 被完整挡住的雷。

    必须先对原始雷型一次性求出"被完整挡住"的集合，再统一删除；否则逐个删除
    会改变后续判定所依赖的雷型，而约束侧是同时对原始雷型取反的，二者会不一致。
    """
    board_key = clue.board_key
    size = board.get_config(board_key, "size")
    rows, cols = size.rows, size.cols
    hidden: list[Position] = []
    for row in range(rows):
        for col in range(cols):
            target = board.get_pos(row, col, board_key)
            if target is None:
                continue
            if board.get_type(target, special="raw") != "F":
                continue
            if _is_fully_occluded(board, clue, target):
                hidden.append(target)
    for target in hidden:
        board.set_value(target, None)


def _reconstruct_x_rule(
    board: Board,
    rule: str,
    rule_data: str | None,
) -> AbstractClueRule:
    """按保存的规则数据重建 X 规则对象。"""
    from minesweepervariants.impl.impl_obj import get_rule

    xrule = get_rule(rule)(board=board, data=rule_data)
    if not isinstance(xrule, AbstractClueRule):
        raise ValueError(f"[1E@'/] 无法重建线索规则 [{rule}]")
    return xrule


def _reconstruct_x_clue(
    pos: Position | None,
    rule: str,
    value_data: Any,
) -> AbstractClueValue:
    """按保存的规则数据与线索模板原样重建 X 线索对象。"""
    from minesweepervariants.impl.impl_obj import get_rule, get_value

    rule_id = get_rule(rule).id
    # deep_wrap 会把内层 list 转成 tuple，避免框架 deep_unwrap 对 list 返回 None。
    data = deep_wrap(value_data)
    clue = get_value(pos, rule_id, data)
    if not isinstance(clue, AbstractClueValue):
        raise ValueError(f"[1E@'/] 无法重建线索规则 [{rule}]")
    return clue


class _OcclusionBoard:
    """
    题板代理：把原始雷变量替换成"相对 center 被遮挡后"的有效变量。

    对雷变量 / 雷值命名空间 c：
        eff(c) = value(c)   当 c 仍有一点可见（至少一个角点没被挡住）
        eff(c) = 0          当 c 被完整挡住（四个角点全被其他雷挡住）
    可见性只由其他雷决定，c 自身的雷不会遮挡自己。两颗斜向相邻的雷
    夹角封死格点时，途经该格点的射线同样被挡住。
    其余接口全部委托给原题板，因此可以直接复用 X 线索对象的约束构造逻辑。
    """

    def __init__(
        self,
        board: Board | None = None,
        center: Position | None = None,
    ) -> None:
        # 某些 X 规则会用 board.__class__() 建造临时空板，
        # 因此这里必须允许无参构造；center=None 时代理退化为普通 Board。
        if board is None:
            board = Board()
        self._board = board
        self._center = center
        self._model = board.get_model()
        self._cache: dict[tuple[int, int, str | None, str], IntVar | None] = {}
        self._sealed_cache: dict[tuple[int, int, str, int, int], IntVar | None] = {}
        # X 规则在 rule 级 create_constraints 中注册的辅助变量（如 2A 的
        # ID_2A / COUNT_2A）必须按线索隔离：它们依赖该线索遮挡后的雷型，
        # 不能写到共享的原题板上，否则不同线索会互相覆盖。
        self._special_vars: dict[
            str, dict[tuple[str, int, int], IntVar]
        ] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._board, name)

    def __getitem__(self, pos: Position) -> Any:
        return self._board[pos]

    def __setitem__(self, pos: Position, value: Any) -> None:
        self._board[pos] = value

    def __contains__(self, item: str) -> bool:
        return item in self._board

    def register_variable_special(
        self, name: str, pos: Position, var: IntVar,
    ) -> None:
        """把 X 规则的辅助变量保存在代理内部，避免不同线索互相覆盖。"""
        self._special_vars.setdefault(name, {})[
            (pos.board_key, pos.col, pos.row)
        ] = var

    def has_variable_special(self, name: str) -> bool:
        return name in self._special_vars or self._board.has_variable_special(name)

    def _proxy_special_var(
        self, pos: Position, name: str,
    ) -> IntVar | None:
        return self._special_vars.get(name, {}).get(
            (pos.board_key, pos.col, pos.row)
        )

    def _resolve_special(self, special: str) -> str:
        return special or self._board.default_special

    def _is_mine_value_special(self, special: str) -> bool:
        resolved = self._resolve_special(special)
        if resolved == "raw":
            return True
        # 雷值规则会注册同名 type namespace；派生出来的计数变量不应被清零。
        return self._board.has_type_special(resolved)

    def _sealed_var(
        self,
        grid_row: int,
        grid_col: int,
        excluded: Position,
    ) -> IntVar | None:
        """返回格点是否被两颗斜向相邻的雷封死；不可能封死时返回 None。

        每个中间变量都与对应的雷变量严格双向等价，保证求解器不能把"实际
        封死"的角点当成可见，也不能反过来制造不存在的封死。
        """
        key = (
            grid_row, grid_col, excluded.board_key,
            excluded.row, excluded.col,
        )
        if key in self._sealed_cache:
            return self._sealed_cache[key]

        size = self._board.get_config(excluded.board_key, "size")
        pairs = _sealed_diagonal_pairs(
            size.rows, size.cols,
            grid_row, grid_col,
            excluded.row, excluded.col,
        )
        if not pairs:
            self._sealed_cache[key] = None
            return None

        pair_vars: list[IntVar] = []
        for index, (first, second) in enumerate(pairs):
            a = self._board.get_pos(first[0], first[1], excluded.board_key)
            b = self._board.get_pos(second[0], second[1], excluded.board_key)
            if a is None or b is None:
                continue
            var_a = self._board.get_variable(a, special="raw")
            var_b = self._board.get_variable(b, special="raw")
            if var_a is None or var_b is None:
                continue
            pair_var = self._model.new_bool_var(
                f"1E@'/_seal_pair_{excluded.board_key}_{grid_row}_{grid_col}_{index}"
            )
            self._model.add_bool_and([var_a, var_b]).only_enforce_if(pair_var)
            self._model.add(pair_var == 1).only_enforce_if([var_a, var_b])
            pair_vars.append(pair_var)
        if not pair_vars:
            self._sealed_cache[key] = None
            return None

        sealed = self._model.new_bool_var(
            f"1E@'/_sealed_{excluded.board_key}_{grid_row}_{grid_col}_"
            f"ex{excluded.row}_{excluded.col}"
        )
        self._model.add_bool_or(pair_vars).only_enforce_if(sealed)
        for pair_var in pair_vars:
            self._model.add_implication(pair_var, sealed)
        self._sealed_cache[key] = sealed
        return sealed

    def _corner_blocker_vars(
        self,
        center: Position,
        pos: Position,
    ) -> list[list[IntVar]]:
        """返回四个角点各自的阻挡变量；无法被挡住的角点用空列表表示。"""
        size = self._board.get_config(pos.board_key, "size")
        rows, cols = size.rows, size.cols
        blocker_sets = _corner_blocker_sets(
            rows, cols,
            center.row, center.col,
            pos.row, pos.col,
        )
        corners = _corner_points(pos.row, pos.col)
        result: list[list[IntVar]] = []
        for index, blockers in enumerate(blocker_sets):
            vars_in_corner: list[IntVar] = []
            for row, col in sorted(blockers):
                blocker = self._board.get_pos(row, col, pos.board_key)
                if blocker is None:
                    continue
                var = self._board.get_variable(blocker, special="raw")
                if var is not None:
                    vars_in_corner.append(var)
            # 两雷夹角封死格点：射线途经这样的格点也看不到后面。
            for grid_row, grid_col in _ray_grid_points(
                rows, cols, center.row, center.col, *corners[index],
            ):
                sealed = self._sealed_var(grid_row, grid_col, pos)
                if sealed is not None:
                    vars_in_corner.append(sealed)
            result.append(vars_in_corner)
        return result

    def _active_var(
        self,
        center: Position,
        pos: Position,
        raw_var: IntVar,
    ) -> IntVar:
        """返回 1 表示 pos 是雷且没有被其他雷完整挡住。"""
        corner_vars = self._corner_blocker_vars(center, pos)

        # corner_blocked[c] 为真，当且仅当第 c 个角点被某颗雷挡住。
        # 只要有一个角点没有任何雷能挡住，pos 就永远至少部分可见，
        # 不可能被"完整挡住"，直接使用原始雷变量即可。
        if any(not blocker_vars for blocker_vars in corner_vars):
            return raw_var

        corner_blocked: list[IntVar] = []
        for index, blocker_vars in enumerate(corner_vars):
            blocked = self._model.new_bool_var(
                f"1E@'/_corner_blocked_{pos.board_key}_{center.row}_{center.col}"
                f"_{pos.row}_{pos.col}_{index}"
            )
            # blocked 与 OR(blocker_vars) 必须严格等价：
            #   blocked => 至少一颗阻挡雷
            #   任一颗阻挡雷 => blocked
            # 两者缺一都会让求解器把“实际被挡住的角点”当成未挡住。
            self._model.add_bool_or(blocker_vars).only_enforce_if(blocked)
            for var in blocker_vars:
                self._model.add_implication(var, blocked)
            corner_blocked.append(blocked)

        # fully_blocked 为真，当且仅当四个角点全部被挡住。
        fully_blocked = self._model.new_bool_var(
            f"1E@'/_fully_blocked_{pos.board_key}_{center.row}_{center.col}"
            f"_{pos.row}_{pos.col}"
        )
        self._model.add_bool_and(corner_blocked).only_enforce_if(fully_blocked)
        self._model.add(fully_blocked == 1).only_enforce_if(corner_blocked)

        active = self._model.new_bool_var(
            f"1E@'/_active_{pos.board_key}_{center.row}_{center.col}_"
            f"{pos.row}_{pos.col}"
        )
        self._model.add_bool_and([raw_var, fully_blocked.Not()]).only_enforce_if(
            active
        )
        self._model.add(active == 1).only_enforce_if(
            [raw_var, fully_blocked.Not()]
        )
        return active

    def _effective_var(self, pos: Position, special: str) -> IntVar | None:
        resolved = self._resolve_special(special)
        if (
            self._center is None
            or pos.board_key != self._center.board_key
            or not self._is_mine_value_special(resolved)
        ):
            return self._board.get_variable(pos, special=resolved)

        key = (pos.col, pos.row, pos.board_key, resolved)
        if key in self._cache:
            return self._cache[key]

        raw_var = self._board.get_variable(pos, special="raw")
        value_var = self._board.get_variable(pos, special=resolved)
        if raw_var is None or value_var is None:
            self._cache[key] = value_var
            return value_var

        active = self._active_var(self._center, pos, raw_var)
        if resolved == "raw":
            self._cache[key] = active
            return active

        # 雷值命名空间可能是任意整数，不能用固定小区间截断。
        eff = self._model.new_int_var(
            -10 ** 9, 10 ** 9,
            f"1E@'/_effective_value_{pos.board_key}_{self._center.row}_"
            f"{self._center.col}_{pos.row}_{pos.col}_{resolved}",
        )
        self._model.add(eff == value_var).only_enforce_if(active)
        self._model.add(eff == 0).only_enforce_if(active.Not())
        self._cache[key] = eff
        return eff

    def get_variable(self, pos: Position, special: str = "") -> IntVar | None:
        resolved = self._resolve_special(special)
        if resolved != "raw":
            var = self._proxy_special_var(pos, resolved)
            if var is not None:
                return var
        return self._effective_var(pos, resolved)

    def batch(
        self,
        positions: Any,
        mode: str,
        drop_none: bool = False,
        *args: Any,
        **kwargs: Any,
    ) -> list[Any]:
        special = kwargs.get("special", args[0] if args else "")
        if mode in ("var", "variable") and (
            self._is_mine_value_special(special)
            or special in self._special_vars
        ):
            result: list[Any] = []
            for pos in positions:
                if drop_none and not self._board.in_bounds(pos):
                    continue
                var = self.get_variable(pos, cast(str, special))
                if var is None and drop_none:
                    continue
                result.append(var)
            return result
        return self._board.batch(
            positions, mode, drop_none=drop_none, *args, **kwargs
        )

    def __call__(
        self,
        target: str = "always",
        mode: str = "none",
        key: str | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> Iterator[tuple[Position, Any]]:
        special = kwargs.get("special", args[0] if args else "")
        if mode in ("var", "variable") and (
            self._is_mine_value_special(special)
            or special in self._special_vars
        ):
            for pos in self._board(target, mode="pos", key=key):
                var = self.get_variable(pos, cast(str, special))
                if var is not None:
                    yield pos, var
        else:
            yield from self._board(target, mode=mode, key=key, *args, **kwargs)


class Data1EAtPrimeSlash(ValueTemplate):
    """[1E@'/] 线索的实际数据：X 的规则 ID / data / X 线索的完整模板。"""

    def __init__(
        self,
        pos: Position | None,
        rule: str,
        rule_data: str | None = None,
        value_data: Any = None,
        is_mine: bool = False,
    ) -> None:
        super().__init__(is_mine=is_mine)
        self.pos = pos
        self.rule = rule
        self.rule_data = rule_data
        self.value_data = (
            _freeze_json(value_data) if value_data is not None
            else dict(_DEFAULT_VALUE_DATA)
        )
        self._xobj: AbstractClueValue | None = None

    def _template(self) -> Template:
        result = super()._template()
        result["data"] = self.value_data
        result["_1EAtPrimeSlash"] = True
        result["rule"] = self.rule
        result["rule_data"] = self.rule_data
        result["value_data"] = self.value_data
        return result

    @classmethod
    def try_from(
        cls,
        data: Template,
        pos: Position | None = None,
    ) -> Data1EAtPrimeSlash | None:
        if not data.get("_1EAtPrimeSlash", False):
            # 兼容把普通右线线索直接当成 X=V 的旧数据
            return cls(pos, "V", None, data)
        value_data = data.get("value_data", data.get("data"))
        if value_data is None:
            value_data = dict(_DEFAULT_VALUE_DATA)
        return cls(
            pos,
            cast(str, data["rule"]),
            cast(str | None, data.get("rule_data")),
            value_data,
        )

    @property
    def xobj(self) -> AbstractClueValue:
        """重建 X 线索对象；这是显示与约束的唯一数据来源。"""
        if self._xobj is None:
            self._xobj = _reconstruct_x_clue(self.pos, self.rule, self.value_data)
        return self._xobj

    @property
    def xvalue(self) -> ValueTemplate | None:
        value = getattr(self.xobj, "value", None)
        return value if isinstance(value, ValueTemplate) else None

    def __repr__(self) -> str:
        text = self.xobj.__repr__()
        if text != "\x00":
            return text
        if (value := self.xvalue) is not None:
            return value.__repr__()
        return "?"

    def compose(self) -> Any:
        if (value := self.xvalue) is not None:
            return value.compose()
        return super().compose()

    def web_component(self) -> Any:
        if (value := self.xvalue) is not None:
            return value.web_component()
        return super().web_component()


class Rule1EAtPrimeSlash(AbstractClueRule):
    id = "1E@'/"
    name = "Full Eyesight@ Occlusion"
    name.zh_CN = "完整视野遮挡"  # pyright: ignore[reportAttributeAccessIssue]
    doc = (
        "1E@'/:X. For every clue, the sight definition is that of 1E@': a cell "
        "is fully seen only if all four of its corner rays are visible. Only a "
        "cell whose four corners are all blocked by other mines counts as fully "
        "occluded and is treated as a non-mine for that clue; a cell with any "
        "visible part keeps its original state. Two diagonally adjacent mines "
        "seal the grid point they share, and rays cannot pass through that "
        "corner to the cells behind it. The clue is the X clue under "
        "this per-clue transformation."
    )
    doc.zh_CN = (
        "1E@'/:X。对于每个线索，以该线索为中心：视野按 1E@' 定义，"
        "四角射线全部可见才算完整看见；只有四个角点全部被其他雷挡住，"
        "该雷才算被完整挡住，在这一条线索中视为非雷；只要还有任意一点可见，"
        "就仍然按原本的雷状态参与计算。两颗斜向相邻的雷夹角封死其共用的格点，"
        "视线不能穿过该角看到后面的格子。不同线索格之间独立。"
    )
    author = ("NT", 2201963934)
    tags = ["Variant", "Local", "Number Clue", "Construction"]
    creation_time = "2026-12-02"

    def __init__(self, board: Board | None = None, data: str | None = None) -> None:
        super().__init__(board, data)
        self.board = board
        # 标准用法是 1E@'/:X；无参数时给出可验证的默认 X=V。
        xdata = data if data else "V"
        from minesweepervariants.impl.impl_obj import get_rule

        rule_id, rule_data = _parse_rule_data(xdata)
        self.xrule = get_rule(rule_id)(board=board, data=rule_data)
        if not isinstance(self.xrule, AbstractClueRule):
            raise ValueError("[1E@'/] 的参数 X 必须是右线规则")
        self.rule_id = self.xrule.id
        self.rule_data = rule_data

    def fill(self, board: Board) -> Board:
        for key in board.get_interactive_keys():
            for pos, _ in board("N", key=key, special="raw"):
                # 每条线索独立地做一次遮挡，再交给 X 计算线索值
                temp = board.clone()
                _occlude_hidden_mines(temp, pos)
                self.xrule.fill(temp)
                xobj = temp.get_value(pos)
                if not isinstance(xobj, AbstractClueValue):
                    raise ValueError(
                        f"[1E@'/] 线索 [{self.rule_id}] 没有在 {pos} 产生线索值"
                    )
                board.set_value(pos, Value1EAtPrimeSlash(
                    pos,
                    rule=self.rule_id,
                    rule_data=self.rule_data,
                    value_data=xobj.json(),
                ))
        return board

    def create_constraints(self, board: Board, switch: Switch) -> None:
        """所有实际约束都由线索对象 Value1EAtPrimeSlash 构造。"""
        return None


class Value1EAtPrimeSlash(AbstractClueValue):
    id = Rule1EAtPrimeSlash.id

    def __init__(
        self,
        pos: Position,
        count: int | None = None,
        rule: str = "V",
        rule_data: str | None = None,
        value_data: Any = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__(pos, *args, **kwargs)
        self.pos = pos
        self.rule = rule
        self.rule_data = rule_data
        if value_data is None and count is not None:
            value_data = {**_DEFAULT_VALUE_DATA, "data": count}
            # 参数 X 可以是任意右线规则（如 2A）；这些规则的线索值模板
            # 除了 data 外还需要 value_type（如 2A 的区域/分组类型）。
            # 构造线索值时必须保留该模板，否则 X=2A 会被 Value2A.from_json
            # 拒绝（缺少 value_type）。
            from minesweepervariants.impl.impl_obj import get_rule

            x_rule = get_rule(self.rule)(board=None, data=self.rule_data)
            x_flag = getattr(x_rule, "flag", None)
            if isinstance(x_flag, int):
                value_data["value_type"] = x_flag
        self.value = Data1EAtPrimeSlash(pos, rule, rule_data, value_data)

    @property
    def count(self) -> int:
        """兼容旧调用：尽可能返回 X 线索的数值，非数字线索返回 0。"""
        xobj = self.value.xobj
        count = getattr(xobj, "count", None)
        if isinstance(count, int) and not isinstance(count, bool):
            return count
        value = getattr(xobj, "value", None)
        if isinstance(value, SingleIntValue):
            return int(value.value)
        return 0

    @classmethod
    def from_json(cls, pos: Position, data: JSONObject) -> AbstractClueValue:
        _data = deep_unwrap(data)
        if not is_value_template(_data):
            raise TypeError("value is not template")
        value = Data1EAtPrimeSlash.try_from(cast(Template, _data), pos)
        if value is None:
            raise ValueError("value is empty")
        return cls(
            pos,
            rule=value.rule,
            rule_data=value.rule_data,
            value_data=value.value_data,
        )

    def _x_clue(self) -> AbstractClueValue:
        """返回按保存的 X 规则与完整模板重建的线索对象。"""
        return self.value.xobj

    def compose(self, board: Board) -> Any:
        """非数字线索必须沿用 X 自己的图形组件，而不是退化成 repr 文本。"""
        return self._x_clue().compose(board)

    def web_component(self, board: Board) -> Any:
        return self._x_clue().web_component(board)

    def high_light(self, board: Board) -> list[Position]:
        temp = board.clone()
        _occlude_hidden_mines(temp, self.pos)
        return self._x_clue().high_light(temp)

    def invalid(self, board: Board) -> bool:
        temp = board.clone()
        _occlude_hidden_mines(temp, self.pos)
        return self._x_clue().invalid(temp)

    def create_constraints(self, board: Board, switch: Switch) -> None:
        model = board.get_model()
        s = switch.get(model, self)

        # X 的约束需要作用在"遮挡后"的雷变量上，并统一由本线索的开关控制。
        from minesweepervariants.impl.rule.sharpRule.Csharp import FakeSwitch

        proxy = _OcclusionBoard(board, self.pos)
        # 某些 X 规则（如 2A）会在 rule 级 create_constraints 中注册并约束
        # 辅助变量（区域编号 / 区域面积等），这些变量必须基于本线索遮挡后的
        # 雷型、在本代理内单独构造，否则线索约束会引用到无约束的共享变量。
        from minesweepervariants.abs.rule import AbstractRule
        from minesweepervariants.impl.impl_obj import get_rule

        if (
            get_rule(self.rule).create_constraints
            is not AbstractRule.create_constraints
        ):
            _reconstruct_x_rule(board, self.rule, self.rule_data).create_constraints(
                proxy, FakeSwitch(s)
            )
        self._x_clue().create_constraints(proxy, FakeSwitch(s))
