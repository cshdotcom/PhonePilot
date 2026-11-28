#!/usr/bin/env python3
"""生成 PhonePilot 客户端应用图标（512x512，electron-builder 自动转换为 ico/icns）。"""
import os

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "..", "client", "build")
os.makedirs(OUT_DIR, exist_ok=True)

SIZE = 512
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))

# 圆角背景 + 深色渐变
R = 96
grad = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
gd = ImageDraw.Draw(grad)
for y in range(SIZE):
    t = y / SIZE
    r = int(15 + 10 * t)
    g = int(23 + 18 * t)
    b = int(42 + 30 * t)
    gd.line([(0, y), (SIZE, y)], fill=(r, g, b, 255))
mask = Image.new("L", (SIZE, SIZE), 0)
md = ImageDraw.Draw(mask)
md.rounded_rectangle([8, 8, SIZE - 8, SIZE - 8], radius=R, fill=255)
img = Image.composite(grad, img, mask)

draw = ImageDraw.Draw(img)
# 青色描边
draw.rounded_rectangle([8, 8, SIZE - 8, SIZE - 8], radius=R, outline=(34, 211, 238, 255), width=6)

# 手机轮廓
px0, py0, px1, py1 = 168, 108, 344, 404
draw.rounded_rectangle([px0, py0, px1, py1], radius=28, outline=(226, 232, 240, 255), width=10)
draw.rounded_rectangle([px0 + 14, py0 + 16, px1 - 14, py0 + 38], radius=8, fill=(100, 116, 139, 255))
# 屏幕 + 自动化轨迹
draw.rounded_rectangle([px0 + 16, py0 + 50, px1 - 16, py1 - 46], radius=10, fill=(15, 23, 42, 255))
for i, (x, y, r) in enumerate([(216, 210, 10), (252, 236, 7), (288, 260, 7), (316, 292, 6)]):
    draw.ellipse([x - r, y - r, x + r, y + r], fill=(34, 211, 238, 255) if i % 2 == 0 else (56, 189, 248, 255))
draw.line([(216, 210), (252, 236), (288, 260), (316, 292)], fill=(34, 211, 238, 255), width=4)
draw.ellipse([316 - 4, 292 - 4, 316 + 4, 292 + 4], fill=(226, 232, 240, 255))
# 底部按钮
draw.ellipse([SIZE // 2 - 26, py1 - 32, SIZE // 2 + 26, py1 - 4], outline=(148, 163, 184, 255), width=5)

out = img.filter(ImageFilter.SMOOTH)
out.save(os.path.join(OUT_DIR, "icon.png"))
img.save(os.path.join(OUT_DIR, "icon.ico"), sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
try:
    img.save(os.path.join(OUT_DIR, "icon.icns"), format="ICNS")
    print("icon.png / icon.ico / icon.icns generated")
except Exception as e:
    print("icon.png / icon.ico generated (icns skipped:", e, ")")
