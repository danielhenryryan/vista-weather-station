"""Draw every screen with sample data into one PNG:  python3 tools/preview.py out.png"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PIL import Image

from vista import alerts, config, lightning, screens, weather

out = sys.argv[1] if len(sys.argv) > 1 else "preview.png"
data, cfg = weather.demo(), config.DEFAULTS
data["alerts"] = alerts.demo()
names = list(screens.SCREENS)
frames = [screens.render(n, data, cfg, {"lightning": lightning.demo()}) for n in names]
frames.append(screens.message("Update", ["Install version 1.2.0?", "", "Middle button = install", "Left or right = cancel"]))
frames.append(screens.message("Wi-Fi setup", ["Join Wi-Fi: Vista-Setup", "Password: hknrtvxyza", "then open on your phone", "http://10.42.0.1"]))
cols, scale, gap = 2, 4, 6
rows = (len(frames) + cols - 1) // cols
sheet = Image.new("L", (cols * (128 * scale + gap) + gap, rows * (64 * scale + gap) + gap), 70)
for i, f in enumerate(frames):
    big = f.convert("L").resize((128 * scale, 64 * scale), Image.NEAREST)
    sheet.paste(big, (gap + (i % cols) * (128 * scale + gap), gap + (i // cols) * (64 * scale + gap)))
sheet.save(out)
print("wrote", out)
