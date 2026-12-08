#!/usr/bin/env python3
# -*- coding:utf-8 -*-
#
# @Time    : 2026-12-08 12:38:08
# @Author  : タナトス (280262810)
# @FileName: HB.py
"""
[HB] 铅笔：无约束左线，线索由不同硬度铅笔绘制而成，
依据周围8格雷数决定4H至4B的9种铅笔绘制风格。

规则说明
--------
[HB] 本身不改变雷的布局，只改变线索的呈现方式：标准数字线索（V）仍然
标明周围八格内的雷数，但同一个数字会依据它周围的雷数（也就是数字本身）
选择 4H、3H、2H、H、HB、B、2B、3B、4B 九种硬度中的一种来绘制。
雷数 0..8 与硬度 4H..4B 一一对应：4H 最硬、笔迹最浅，4B 最软、笔迹最浓。

实现上，规则在构建约束时不引入任何会改变雷布局的条件，只在最终图片上
做后处理，用对应硬度的铅笔风格重绘线索数字。
"""

from __future__ import annotations

import math
import pathlib
import random
from typing import TYPE_CHECKING, Optional

from PIL import Image, ImageDraw, ImageFont

import minesweepervariants
from minesweepervariants.abs.Lrule import AbstractMinesRule
from minesweepervariants.abs.Rrule import AbstractClueValue
from minesweepervariants.board import Board
from minesweepervariants.utils.image_create import (
    register_final_image_postprocess_callback,
)
from minesweepervariants.utils.tool import get_logger

if TYPE_CHECKING:
    from minesweepervariants.impl.summon.solver import Switch


# 周围雷数 0..8 依次对应 4H..4B：
# 4H 最硬、笔迹最浅；4B 最软、笔迹最浓。
PENCIL_HARDNESS = ("4H", "3H", "2H", "H", "HB", "B", "2B", "3B", "4B")


class RuleHB(AbstractMinesRule):
    """[HB] 铅笔：无约束左线，仅改变线索的绘制风格。"""

    id = "HB"
    name = "HB"
    name.zh_CN = "铅笔"  # type: ignore[attr-defined]
    doc = (
        "No-constraint left-line rule. The clues are drawn with pencils of "
        "different hardness: the number of mines in the surrounding eight "
        "cells selects one of nine pencil styles from 4H to 4B."
    )
    doc.zh_CN = (  # type: ignore[attr-defined]
        "铅笔：无约束左线，线索由不同硬度铅笔绘制而成，"
        "依据周围8格雷数决定4H至4B的9种铅笔绘制风格。"
    )
    author = ("タナトス", 280262810)
    tags = ["Creative", "Fun", "Local"]
    creation_time = "2026-12-08 12:38:08"

    def __init__(self, board: Board | None = None, data: str | None = None) -> None:
        super().__init__(board, data)
        # 注册图片后处理回调，key 使用 "HB" 保证唯一。
        register_final_image_postprocess_callback(
            self._apply_pencil_style,
            key="HB",
        )

    # ------------------------------------------------------------------
    # 约束
    # ------------------------------------------------------------------
    def create_constraints(self, board: Board, switch: "Switch") -> None:
        """无约束左线：不添加任何会改变雷布局的约束。

        仍然取出规则的激活变量 ``s``，并加入恒真条件 ``s or not s``，
        让本规则在开关模型中保持与其他规则一致的结构，同时语义上不产生
        任何限制。雷布局完全由其它规则（默认自动补上的 [V]）决定。
        """
        model = board.get_model()
        s = switch.get(model, self)
        model.add_bool_or([s, s.Not()])

    # ------------------------------------------------------------------
    # 硬度映射
    # ------------------------------------------------------------------
    @staticmethod
    def pencil_hardness(count: int) -> str:
        """把周围雷数 0..8 映射为铅笔硬度 4H..4B。"""
        if not 0 <= count <= 8:
            raise ValueError(f"mine count out of range: {count}")
        return PENCIL_HARDNESS[count]

    # ------------------------------------------------------------------
    # 图片后处理
    # ------------------------------------------------------------------
    def _apply_pencil_style(
        self,
        image: Image.Image,
        board: Optional[Board] = None,
        config: Optional[dict] = None,
    ) -> Image.Image:
        """把题板中的数字线索按铅笔硬度重新绘制。"""
        if board is None:
            return image
        if image.mode != "RGBA":
            image = image.convert("RGBA")
        try:
            self._draw_all_cells(image, board, config or {})
        except Exception as exc:  # 渲染失败时回退原图，避免生成中断
            get_logger().error(f"[HB] pencil rendering failed: {exc}")
        return image

    def _draw_all_cells(self, image: Image.Image, board: Board, config: dict) -> None:
        cell_size = float(config.get("cell_size", 100) or 100)
        margin_ratio = float(
            config.get("margin", {}).get("top_left_right_ratio", 0.7)
        )
        margin = cell_size * margin_ratio
        font = self._load_font(config, cell_size)

        x_offset = margin
        for key in board.get_board_keys():
            boundary = board.boundary(key)
            cols = len(board.get_row_pos(boundary))
            rows = len(board.get_col_pos(boundary))
            if cols <= 0 or rows <= 0:
                x_offset += margin
                continue

            grid_type = self._grid_type(board, key)
            if grid_type == "hex":
                # 六边形题板的绘制坐标与方板不同，这里只按方板宽度推进，
                # 不在此类题板上绘制铅笔风格。
                hex_size = cell_size / math.sqrt(3)
                board_width = (cols - 1) * (1.5 * hex_size) + 2 * hex_size
                x_offset += board_width + margin
                continue

            for pos, obj in board(mode="object", key=key):
                if obj is None or not isinstance(obj, AbstractClueValue):
                    continue
                count = self._clue_count(board, pos, obj)
                if count is None or not (0 <= count <= 8):
                    continue
                self._draw_clue(
                    image,
                    pos,
                    obj,
                    count,
                    cell_size,
                    margin,
                    x_offset,
                    font,
                )

            x_offset += cols * cell_size + margin

    @staticmethod
    def _grid_type(board: Board, key: str) -> str:
        try:
            grid_type = board.get_config(key, "grid_type")  # type: ignore[call-arg]
            if grid_type:
                return str(grid_type)
        except Exception:
            pass
        # 与 image_create 一致：通过线索类型判断六边形题板。
        for _, obj in board(mode="object", key=key):
            if obj is None:
                continue
            try:
                if obj.type() == b"3H":
                    return "hex"
            except Exception:
                continue
        return "square"

    @staticmethod
    def _clue_count(board: Board, pos, obj: AbstractClueValue) -> Optional[int]:
        """取得线索对应的周围雷数。"""
        count = getattr(obj, "count", None)
        if isinstance(count, int):
            return count

        # 答案题板上仍保留雷，可直接统计周围八格。
        total = 0
        found_mine = False
        for neighbor in pos.neighbors(2):
            if not board.is_valid(neighbor):
                continue
            if board.get_type(neighbor, special="raw") == "F":
                total += 1
                found_mine = True
        if found_mine:
            return total

        text = str(obj)
        if text.isdigit():
            return int(text)
        return None

    def _draw_clue(
        self,
        image: Image.Image,
        pos,
        obj: AbstractClueValue,
        count: int,
        cell_size: float,
        margin: float,
        x_offset: float,
        font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    ) -> None:
        x0 = x_offset + pos.col * cell_size
        y0 = margin + pos.row * cell_size
        center_x = x0 + cell_size / 2
        center_y = y0 + cell_size / 2

        # 采样格子角落的实际底色，保留染色/背景等效果。
        sample_x = int(min(max(x0 + cell_size * 0.22, 0), image.width - 1))
        sample_y = int(min(max(y0 + cell_size * 0.22, 0), image.height - 1))
        sample = image.getpixel((sample_x, sample_y))
        if isinstance(sample, tuple):
            if len(sample) == 4:
                fill = sample
            else:
                fill = (sample[0], sample[1], sample[2], 255)
        else:
            fill = (0, 0, 0, 255)

        draw = ImageDraw.Draw(image, "RGBA")

        # 覆盖中心区域后重绘，避开网格线与角标。
        inset = cell_size * 0.16
        draw.rectangle(
            [x0 + inset, y0 + inset, x0 + cell_size - inset, y0 + cell_size - inset],
            fill=fill,
        )

        text = str(obj)
        if not text or text == "\x00":
            text = str(count)

        hardness = self.pencil_hardness(count)
        # t: 0 = 4H（最硬、最浅），1 = 4B（最软、最浓）
        t = PENCIL_HARDNESS.index(hardness) / 8.0
        r, g, b = fill[:3]
        luminance = 0.299 * r + 0.587 * g + 0.114 * b
        if luminance < 128:
            value = int(round(90 + 165 * t))      # 暗底：浅灰 -> 白
        else:
            value = int(round(165 - 145 * t))     # 亮底：浅灰 -> 近黑
        alpha = int(round(150 + 105 * t))
        color = (value, value, value, alpha)
        stroke_width = max(0, int(round(cell_size * (0.004 + 0.012 * t))))

        draw.text(
            (center_x, center_y),
            text,
            font=font,
            fill=color,
            anchor="mm",
            stroke_width=stroke_width,
            stroke_fill=color,
        )

        # 软铅笔的笔迹更容易在周围留下石墨颗粒。
        if t > 0:
            rng = random.Random(
                f"HB:{pos.board_key}:{pos.col}:{pos.row}:{hardness}"
            )
            speckles = int(round(4 + 14 * t))
            for _ in range(speckles):
                angle = rng.random() * math.tau
                radius = cell_size * (0.28 + rng.random() * 0.12)
                px = center_x + math.cos(angle) * radius
                py = center_y + math.sin(angle) * radius
                dot = max(1.0, cell_size * 0.006 * (1.0 + t))
                dot_alpha = int(30 + 70 * t)
                draw.ellipse(
                    [px - dot, py - dot, px + dot, py + dot],
                    fill=(value, value, value, dot_alpha),
                )

    @staticmethod
    def _load_font(config: dict, cell_size: float):
        assets = config.get("assets", "assets")
        font_name = config.get("font", {}).get("name", "CopperplateCC-Heavy.ttf")
        font_path = pathlib.Path(minesweepervariants.__path__[0]) / assets / font_name
        size = max(1, int(round(cell_size * 0.6)))
        try:
            return ImageFont.truetype(str(font_path), size)
        except OSError:
            return ImageFont.load_default(size=size)
