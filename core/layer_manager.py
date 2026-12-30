"""Layer manager: depth-ordered compositing with per-layer treatment.

The scene is built as named layers at depths (far city -> mid street ->
character -> foreground rain).  Each layer carries its own blur
(atmospheric softness grows with distance, foreground rain is out of
focus the other way) and opacity, so depth reads from focus and fog,
not just overlap.  The character layer stays sharp -- found edges --
while everything behind/ahead of it loses edge quality on purpose.
"""
from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageFilter


@dataclass
class Layer:
    name: str
    image: Image.Image          # RGBA, canvas-sized
    depth: float = 0.0          # 0 far background .. 1 foreground
    opacity: float = 1.0
    blur: float = 0.0           # px at final resolution


class LayerManager:
    def __init__(self, width, height):
        self.w, self.h = width, height
        self.layers = []

    def add(self, name, image, depth=0.0, opacity=1.0, blur=0.0):
        if image.size != (self.w, self.h):
            image = image.resize((self.w, self.h), Image.LANCZOS)
        layer = Layer(name, image.convert("RGBA"), depth, opacity, blur)
        self.layers.append(layer)
        return layer

    def composite(self, background=(5, 9, 18, 255)):
        """Flatten far-to-near.  Returns an RGB image."""
        out = Image.new("RGBA", (self.w, self.h), background)
        for layer in sorted(self.layers, key=lambda l: l.depth):
            img = layer.image
            if layer.blur > 0:
                img = img.filter(ImageFilter.GaussianBlur(layer.blur))
            if layer.opacity < 1.0:
                alpha = img.split()[3].point(
                    lambda a: int(a * layer.opacity))
                img = img.copy()
                img.putalpha(alpha)
            out.alpha_composite(img)
        return out.convert("RGB")

    def names(self):
        return [l.name for l in sorted(self.layers, key=lambda l: l.depth)]
