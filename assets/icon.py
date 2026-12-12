"""Build the app icon from the same five bars as the library mark."""
from PIL import Image, ImageDraw
from pathlib import Path

image = Image.new("RGBA", (1024, 1024))
mask = Image.new("L", image.size)
ImageDraw.Draw(mask).rounded_rectangle((68,68,956,956), radius=204, fill=255)
draw = ImageDraw.Draw(image)
for y in range(1024):
    t=y/1024
    draw.line((0, y, 1024, y), fill=(int(103-54*t),int(131-76*t),int(252-55*t)))
image.putalpha(mask)
for i,height in enumerate([168,382,558,314,204]):
    x=512+(i-2)*131
    draw.rounded_rectangle((x-42,512-height//2,x+42,512+height//2),radius=42,fill="white")
image.save(Path(__file__).with_name("app.icns"))
