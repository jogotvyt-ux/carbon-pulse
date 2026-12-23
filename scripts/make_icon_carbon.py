# -*- coding: utf-8 -*-
"""
Gera assets/carbonpulse.ico (placehold enquanto a logo oficial nao esta em
arquivo): fundo preto-carbono com anel vermelho-sangue e raio branco.
Quando a logo oficial estiver salva em assets/, rode make_icon_from_logo.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "carbonpulse.ico"
OUT_PNG = ROOT / "assets" / "carbonpulse.png"
S = 512

img = Image.new("RGBA", (S, S), (10, 10, 12, 255))
d = ImageDraw.Draw(img)
# anel de pulso (estilo eletrocardiograma circular) - cores solidas
d.arc([70, 70, S - 70, S - 70], start=200, end=340, fill=(200, 16, 46, 255), width=24)
d.arc([70, 70, S - 70, S - 70], start=200, end=340, fill=(255, 90, 120, 255), width=8)
# linha do pulso
pontos = [(70, 300), (150, 300), (185, 240), (225, 350), (260, 270), (300, 300), (442, 300)]
d.line(pontos, fill=(255, 45, 85, 255), width=14, joint="curve")
# raio
bolt = [(285, 95), (180, 285), (255, 275), (200, 420), (330, 245), (258, 255), (330, 95)]
d.polygon(bolt, fill=(250, 250, 252, 255))

img.save(OUT_PNG)
img.save(OUT, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print("icone:", OUT)
print("png:", OUT_PNG)
