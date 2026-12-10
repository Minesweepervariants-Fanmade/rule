#!/usr/bin/env python3
# -*- coding:utf-8 -*-
#
# @Time    : 2026/12/10
# @Author  : タナトス (280262810)
# @FileName: CRT.py
"""
[CRT] 显像管 (CRT)
无约束左线，生成的图片进行后处理，模拟荧光屏添加扫描线、屏幕曲率。
使用 Blender 显像管场景渲染：曲面屏幕取自 assets/blender_template/crt.blend，
扫描线由脚本注入到屏幕材质中，从而跟随曲面一起弯曲。
"""

from minesweepervariants.abs.Lrule import AbstractMinesRule
from minesweepervariants.utils.image_create import register_final_image_postprocess_callback
from minesweepervariants.utils.tool import get_logger
from .BLENDER import RuleBLENDER


# 显像管场景模板名（对应 assets/blender_template/crt.blend）
_CRT_TEMPLATE_KEY = "crt"
# 屏幕材质中扫描线的空间频率：数值越大扫描线越密
_CRT_SCANLINE_SCALE = 44.0
# 场景灯光强度与屏幕自发光强度（压低反光、保证题目可读）
_CRT_LIGHT_ENERGY = 40.0
_CRT_EMISSION_STRENGTH = 1.0
_CRT_ROUGHNESS = 0.5


_CRT_RENDER_SCRIPT = '''
import bpy
import sys

argv = sys.argv
if "--" in argv:
    argv = argv[argv.index("--") + 1:]
else:
    argv = []
if len(argv) < 4:
    raise RuntimeError("需要输入图片路径、输出图片路径、模板路径和随机种子")
input_path = argv[0].replace("\\\\", "/")
output_path = argv[1].replace("\\\\", "/")
template_path = argv[2].replace("\\\\", "/")
random_seed = int(argv[3])

bpy.ops.wm.open_mainfile(filepath=template_path)

img = bpy.data.images.load(input_path, check_existing=False)
w, h = img.size
aspect = w / float(h)

tex_node = None
crt_mat = None
for mat in bpy.data.materials:
    if mat.use_nodes and mat.node_tree:
        node = mat.node_tree.nodes.get("InputImage")
        if node is not None:
            tex_node = node
            crt_mat = mat
            break
if tex_node is None:
    raise RuntimeError("模板中未找到名为 InputImage 的图像纹理节点")
tex_node.image = img
tex_node.extension = 'EXTEND'

scene = bpy.context.scene

# 曲面屏幕按输入图片的宽高比横向缩放，保持题目不变形
screen = bpy.data.objects.get("Screen")
if screen is not None:
    screen.scale.x = aspect
# 隐藏模板单独的扫描线面片，改为在屏幕材质内注入扫描线（跟随曲面）
scanlines = bpy.data.objects.get("Scanlines")
if scanlines is not None:
    scanlines.hide_render = True
    scanlines.hide_viewport = True

if crt_mat is not None and crt_mat.node_tree is not None:
    nt = crt_mat.node_tree
    nodes = nt.nodes
    links = nt.links
    principled = nodes.get("Principled BSDF")
    if principled is not None:
        if "Roughness" in principled.inputs:
            principled.inputs["Roughness"].default_value = %(roughness)s
        if "Emission Strength" in principled.inputs:
            principled.inputs["Emission Strength"].default_value = %(emission)s

        texcoord = nodes.new("ShaderNodeTexCoord")
        mapping = nodes.new("ShaderNodeMapping")
        wave = nodes.new("ShaderNodeTexWave")
        ramp = nodes.new("ShaderNodeValToRGB")
        mix = nodes.new("ShaderNodeMix")

        mapping.inputs["Scale"].default_value = (1.0, 1.0, %(freq)s)
        try:
            wave.wave_type = 'BANDS'
            wave.bands_direction = 'Z'
            wave.wave_profile = 'SAW'
        except Exception:
            pass
        # dark scanlines: ramp outputs dark/bright stripes
        ramp.color_ramp.elements[0].position = 0.35
        ramp.color_ramp.elements[0].color = (0.65, 0.65, 0.65, 1.0)
        ramp.color_ramp.elements[1].position = 0.65
        ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

        mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'
        # Factor
        if "Factor" in mix.inputs:
            mix.inputs["Factor"].default_value = 1.0
        else:
            mix.inputs[0].default_value = 1.0

        # connect mapping -> wave
        if "Object" in texcoord.outputs:
            links.new(texcoord.outputs["Object"], mapping.inputs["Vector"])
        else:
            links.new(texcoord.outputs[3], mapping.inputs["Vector"])
        links.new(mapping.outputs["Vector"], wave.inputs["Vector"])
        # wave -> ramp
        wave_fac = wave.outputs.get("Fac") or wave.outputs.get("Factor") or wave.outputs[0]
        ramp_fac = ramp.inputs.get("Fac") or ramp.inputs.get("Factor") or ramp.inputs[0]
        links.new(wave_fac, ramp_fac)

        # mix inputs A/B for RGBA in Blender 4/5
        a_sock = mix.inputs.get("A") if "A" in mix.inputs else None
        b_sock = mix.inputs.get("B") if "B" in mix.inputs else None
        if a_sock is None:
            a_sock = mix.inputs[6]
        if b_sock is None:
            b_sock = mix.inputs[7]
        links.new(tex_node.outputs["Color"], a_sock)
        links.new(ramp.outputs["Color"], b_sock)

        out_sock = mix.outputs.get("Result") if "Result" in mix.outputs else mix.outputs[2]
        for name in ("Base Color", "Emission Color"):
            if name in principled.inputs:
                sock = principled.inputs[name]
                for link in list(sock.links):
                    links.remove(link)
                links.new(out_sock, sock)

# 降低反光，避免屏幕中央出现刺眼的高光
light = bpy.data.objects.get("Light")
if light is not None and light.type == 'LIGHT':
    light.data.energy = %(light)s

# 相机后退，保证不同宽高比的曲面屏都完整入镜
cam = scene.camera
if cam is not None:
    cam.location.y = -3.2 * max(1.0, aspect)

# 输出分辨率与输入同宽高比，最长边不超过 1024
scale = 1024.0 / max(w, h)
scene.render.resolution_x = max(2, round(w * scale))
scene.render.resolution_y = max(2, round(h * scale))
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.filepath = output_path

# 使用 Standard 色彩管理，保持题板原本的白底/黑底观感
scene.view_settings.view_transform = 'Standard'
scene.view_settings.look = 'None'
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0

scene["RandomSeed"] = random_seed
bpy.ops.render.render(write_still=True)
''' % {
    "freq": _CRT_SCANLINE_SCALE,
    "light": _CRT_LIGHT_ENERGY,
    "emission": _CRT_EMISSION_STRENGTH,
    "roughness": _CRT_ROUGHNESS,
}


class RuleCRT(RuleBLENDER):
    """[CRT] 显像管: 无约束左线，图片后处理模拟荧光屏扫描线与屏幕曲率。"""

    id = "CRT"
    name = "CRT"
    name.zh_CN = "显像管"
    doc = (
        "No-constraint left-line rule. Post-processes the generated image to "
        "simulate a CRT screen with scanlines and screen curvature."
    )
    doc.zh_CN = "显像管: 无约束左线，生成的图片进行后处理，模拟荧光屏添加扫描线、屏幕曲率。"
    author = ("タナトス", 280262810)
    tags = ["Creative", "Fun"]
    creation_time = "2026-12-10"

    def __init__(self, board=None, data=None) -> None:
        AbstractMinesRule.__init__(self, board, data)
        self.template_key = _CRT_TEMPLATE_KEY
        self.blender_exec = self._find_blender()
        self.template_path = None
        if self.blender_exec is None:
            get_logger().warning(
                "[CRT] 未找到 Blender 可执行文件，后处理将跳过并返回原图。"
                "请安装 Blender 并确保 `blender` 命令在 PATH 中，"
                "或设置环境变量 BLENDER_EXECUTABLE。"
            )
            return
        self.template_path = self._find_template()
        if self.template_path is None:
            get_logger().warning("[CRT] 未找到显像管场景模板 crt.blend，后处理将跳过并返回原图。")
            return
        register_final_image_postprocess_callback(self._apply_blender_render, key="CRT")
        get_logger().info(f"[CRT] 显像管后处理已注册，使用模板: {self.template_path}")

    def _generate_template_script(self, input_path: str, output_path: str, template_path: str) -> str:
        """返回显像管场景的 Blender 渲染脚本。"""
        return _CRT_RENDER_SCRIPT

    def create_constraints(self, board, switch) -> None:
        """无约束，不添加任何 CP-SAT 约束。"""
        model = board.get_model()
        switch.get(model, self)
        return
