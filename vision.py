# -*- coding: utf-8 -*-
from typing import Tuple, List
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont
from skimage.metrics import structural_similarity as ssim

def _pil_to_cv(img: Image.Image) -> np.ndarray:
    arr = np.array(img.convert("RGB"))
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)

def compare_images(upload_pil: Image.Image, template_pil: Image.Image, threshold: float = 0.78):
    up = _pil_to_cv(upload_pil)
    tp = _pil_to_cv(template_pil)
    h, w = up.shape[:2]
    tp = cv2.resize(tp, (w, h), interpolation=cv2.INTER_AREA)
    up_g = cv2.cvtColor(up, cv2.COLOR_BGR2GRAY)
    tp_g = cv2.cvtColor(tp, cv2.COLOR_BGR2GRAY)
    score, diff = ssim(up_g, tp_g, full=True)
    diff_u8 = ((1 - diff) * 255).astype("uint8")
    _, th = cv2.threshold(diff_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    th = cv2.medianBlur(th, 5)
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    bboxes = []
    for c in cnts:
        x,y,wc,hc = cv2.boundingRect(c)
        if wc*hc < 2000:
            continue
        bboxes.append((x,y,x+wc,y+hc))
    return (score >= threshold), float(score), bboxes

def _font(size=120):
    import os
    for fp in [r"C:\Windows\Fonts\mingliu.ttc", r"C:\Windows\Fonts\mingliu.ttf"]:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except:
                pass
    return ImageFont.load_default()

def overlay_text(img: Image.Image, text: str, rgb: Tuple[int,int,int], size: int) -> Image.Image:
    im = img.convert("RGBA")
    overlay = Image.new("RGBA", im.size, (0,0,0,0))
    d = ImageDraw.Draw(overlay)
    font = _font(size)
    bbox = d.textbbox((0,0), text, font=font)
    tw, th = bbox[2]-bbox[0], bbox[3]-bbox[1]
    x = (im.width - tw)//2
    y = int(im.height*0.05)
    d.rectangle([x-30, y-20, x+tw+30, y+th+20], fill=(255,255,255,180))
    d.text((x, y), text, fill=(*rgb,255), font=font)
    return Image.alpha_composite(im, overlay).convert("RGB")

def draw_bboxes(img: Image.Image, bboxes: List[Tuple[int,int,int,int]], color=(255,0,0), width=10) -> Image.Image:
    im = img.copy()
    d = ImageDraw.Draw(im)
    for (x1,y1,x2,y2) in bboxes:
        d.rectangle([x1,y1,x2,y2], outline=color, width=width)
    return im
