#!/usr/bin/env python3
# -*- coding:utf-8 -*-
"""
[1E#] 视野 + 标签：包含以下规则:
[1E], [1E'], [1E*], [1EK], [1E>], [1F], [1EQ],
[1E@], [1E@'], [1ES], [1Eエ], [1E[]], [2DE]
"""
from minesweepervariants.board import Board
from . import AbstractClueSharp


class Rule1Esharp(AbstractClueSharp):
    id = "1E#"
    name = "Eyesight + Label"
    name.zh_CN = "视野 + 标签"
    doc = (
        "Includes the following rules: [1E], [1E'], [1E*], [1EK], [1E>], "
        "[1F], [1EQ], [1E@], [1E@'], [1ES], [1Eエ], [1E[]], [2DE]"
    )
    doc.zh_CN = (
        "包含以下规则: [1E], [1E'], [1E*], [1EK], [1E>], [1F], [1EQ], "
        "[1E@], [1E@'], [1ES], [1Eエ], [1E[]], [2DE]"
    )
    tags = ["Original", "Local"]
    creation_time = "2026-12-02"
    author = ("NT", 2201963934)

    def __init__(self, board: "Board" = None, data=None) -> None:
        rules_name = [
            "1E",
            "1E'",
            "1E*",
            "1EK",
            "1E>",
            "1F",
            "1EQ",
            "1E@",
            "1E@'",
            "1ES",
            "1Eエ",
            "1E[]",
            "2DE",
        ]
        super().__init__(rules_name, board, data)
