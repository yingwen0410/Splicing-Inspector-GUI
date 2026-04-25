# -*- coding: utf-8 -*-
import os, json
import shutil
from pathlib import Path
from dataclasses import dataclass
from typing import Dict, List, Optional

from PIL import Image
from utils import normalize_code

import openpyxl


def get_default_data_dir() -> Path:
    """Default template storage location.

    Preference order:
    1) D:\AI test\templates   (per your production workflow)
    2) %USERPROFILE%\JieLiaoAI\templates
    """
    d_root = Path(r"D:\AI test")
    if d_root.exists():
        return d_root / "templates"
    return Path(os.path.expanduser("~")) / "JieLiaoAI" / "templates"
@dataclass
class TemplateItem:
    code: str
    image_path: str
    features: List[str]

class TemplateDB:
    """In-memory template DB.

    Backward compatibility: some older entrypoints instantiated this class as
    `TemplateDB(folder)`. To prevent packaged-version mismatches from crashing
    at startup, we accept an optional folder here and auto-load.
    """

    def __init__(self, folder: Optional[str] = None):
        self.items: Dict[str, TemplateItem] = {}
        self.root: str = ""
        if folder:
            self.load_from_folder(folder)

    def load_from_folder(self, folder: str) -> None:
        folder = os.path.abspath(folder)
        index_path = os.path.join(folder, "index.json")
        if not os.path.exists(index_path):
            raise FileNotFoundError("找不到 templates/index.json")
        with open(index_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        items = {}
        for k, v in data.items():
            code = normalize_code(k)
            img_rel = v.get("image", "")
            img_path = os.path.join(folder, img_rel)
            feats = v.get("features", []) or []
            feats = [str(x).strip() for x in feats if str(x).strip()]
            if not os.path.exists(img_path):
                raise FileNotFoundError(f"代碼 {code} 的圖片不存在：{img_path}")
            items[code] = TemplateItem(code=code, image_path=img_path, features=feats)

        self.items = items
        self.root = folder

    def export_to_folder(self, folder: str) -> None:
        os.makedirs(folder, exist_ok=True)
        images_dir = os.path.join(folder, "images")
        os.makedirs(images_dir, exist_ok=True)

        out = {}
        for code, item in self.items.items():
            ext = os.path.splitext(item.image_path)[1].lower() or ".jpg"
            dst = os.path.join(images_dir, f"{code}{ext}")
            if os.path.abspath(item.image_path) != os.path.abspath(dst):
                try:
                    with open(item.image_path, "rb") as rf:
                        b = rf.read()
                    with open(dst, "wb") as wf:
                        wf.write(b)
                except Exception:
                    Image.open(item.image_path).save(dst)
            out[code] = {"image": f"images/{os.path.basename(dst)}", "features": item.features}

        with open(os.path.join(folder, "index.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)

    def has_code(self, code: str) -> bool:
        return normalize_code(code) in self.items

    def get(self, code: str) -> TemplateItem:
        code = normalize_code(code)
        if code not in self.items:
            raise KeyError("代碼不存在")
        return self.items[code]

    def all_codes(self) -> List[str]:
        return sorted(self.items.keys())

    def add(self, code: str, image_path: str, features: Optional[List[str]] = None) -> None:
        code = normalize_code(code)
        if not code:
            raise ValueError("代碼不可為空")
        if not os.path.exists(image_path):
            raise FileNotFoundError("圖片不存在")
        self.items[code] = TemplateItem(code=code, image_path=os.path.abspath(image_path), features=features or [])

    def delete(self, code: str) -> None:
        code = normalize_code(code)
        if code in self.items:
            del self.items[code]

    def export_to_xlsx(self, out_path: str) -> str:
        """匯出目前範本成 xlsx（不內嵌圖片，以路徑/檔名記錄）。"""
        out_path = os.path.abspath(out_path)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "範本"
        ws.append(["代碼", "圖片", "特徵"])
        for code in self.all_codes():
            item = self.items[code]
            feats = " ; ".join(item.features or [])
            ws.append([code, os.path.relpath(item.image_path, os.path.dirname(out_path)), feats])
        for col in ("A", "B", "C"):
            ws.column_dimensions[col].width = 28
        wb.save(out_path)
        return out_path

    def import_from_xlsx(self, xlsx_path: str, images_base: str | None = None) -> None:
        """從 xlsx 匯入範本。預期欄位：代碼 / 圖片 / 特徵。
        - images_base: 圖片相對路徑基準（預設為 xlsx 同資料夾）
        """
        xlsx_path = os.path.abspath(xlsx_path)
        if images_base is None:
            images_base = os.path.dirname(xlsx_path)
        wb = openpyxl.load_workbook(xlsx_path)
        ws = wb.active
        header = [str(c.value).strip() if c.value is not None else "" for c in next(ws.iter_rows(min_row=1, max_row=1))]
        # 嘗試找欄位索引
        def idx(name: str) -> int:
            for i, h in enumerate(header):
                if h == name:
                    return i
            return -1

        i_code = idx("代碼")
        i_img = idx("圖片")
        i_feat = idx("特徵")
        if i_code < 0 or i_img < 0:
            raise ValueError("範本 xlsx 欄位需包含：代碼、圖片（可選：特徵）")

        items: Dict[str, TemplateItem] = {}
        for row in ws.iter_rows(min_row=2):
            code = normalize_code(str(row[i_code].value or "").strip())
            if not code:
                continue
            img_cell = str(row[i_img].value or "").strip()
            if not img_cell:
                raise ValueError(f"代碼 {code} 的圖片欄位為空")
            img_path = img_cell
            if not os.path.isabs(img_path):
                img_path = os.path.join(images_base, img_cell)
            img_path = os.path.abspath(img_path)
            if not os.path.exists(img_path):
                raise FileNotFoundError(f"代碼 {code} 的圖片不存在：{img_path}")

            feats = []
            if i_feat >= 0:
                feats_raw = str(row[i_feat].value or "").strip()
                if feats_raw:
                    feats = [x.strip() for x in feats_raw.replace("\n", ";").split(";") if x.strip()]

            items[code] = TemplateItem(code=code, image_path=img_path, features=feats)

        self.items = items
        self.root = images_base


def _find_external_templates_dir() -> Path | None:
    """Try to locate a user-provided templates folder when bundled templates are missing.

    Common layout when user unzips the project and then runs the built EXE:
      <root>\templates\index.json
      <root>\dist\JieLiaoAI\JieLiaoAI.exe

    We therefore search a few predictable relative locations from sys.executable,
    plus the current working directory.
    """
    candidates: list[Path] = []

    # From exe location
    try:
        exe_dir = Path(getattr(sys, 'executable', '')).resolve().parent
        candidates.extend([
            exe_dir / 'templates',
            exe_dir.parent / 'templates',
            exe_dir.parent.parent / 'templates',
        ])
    except Exception:
        pass

    # From working directory
    try:
        cwd = Path.cwd().resolve()
        candidates.extend([
            cwd / 'templates',
            cwd.parent / 'templates',
        ])
    except Exception:
        pass

    # As a last resort, next to this python file (dev mode)
    try:
        candidates.append(Path(__file__).resolve().parent / 'templates')
    except Exception:
        pass

    for c in candidates:
        try:
            if (c / 'index.json').exists():
                return c
        except Exception:
            continue
    return None


class TemplateManager(TemplateDB):
    def get_image_abs(self, code: str) -> str | None:
        """Return absolute image path for a code (or None)."""
        item = self.items.get(code.upper())
        return item.image_path if item else None

    """GUI-friendly template manager.

    Key point: templates must be editable and persistent. When packaged with
    PyInstaller, bundled files are read-only. Therefore we copy bundled
    templates into a writable data folder on first run, and always operate
    on that folder.
    """

    def __init__(self, index_json_path: Optional[str] = None):
        super().__init__()

        # 1) Determine bundled templates folder (read-only in packaged mode)
        bundled_folder = None
        if index_json_path:
            try:
                bundled_folder = Path(index_json_path).resolve().parent
            except Exception:
                bundled_folder = None
        if bundled_folder is None:
            bundled_folder = Path(__file__).resolve().parent / "templates"

        # If bundled templates are not present (common when build script forgot --add-data),
        # fall back to a templates folder placed next to the project or EXE.
        if not (bundled_folder / 'index.json').exists():
            ext = _find_external_templates_dir()
            if ext is not None:
                bundled_folder = ext

        # 2) Determine writable data folder
        # 2) Determine writable data folder
        # Prefer a templates folder that sits next to this project zip (common layout:
        #   <root>	emplates\index.json
        #   <root>\dist\JieLiaoAI\JieLiaoAI.exe
        # ) so images can be loaded immediately without relying on %APPDATA% cache.
        external_templates = _find_external_templates_dir()
        if external_templates is not None and (external_templates / "index.json").exists() and (external_templates / "images").exists():
            data_templates = external_templates
        else:
            data_templates = get_default_data_dir()
            data_templates.mkdir(parents=True, exist_ok=True)

        # 3) If data folder does not have a usable index.json (or images are missing), seed it from bundled
        def _is_invalid_templates(folder: Path) -> bool:
            idx_path = folder / "index.json"
            if not idx_path.exists():
                return True
            try:
                data = json.loads(idx_path.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or not data:
                    return True
                # Validate at least one referenced image exists; if any referenced image is missing, treat as invalid.
                for k, v in data.items():
                    if isinstance(v, dict):
                        rel = v.get("image") or v.get("img") or ""
                        if rel:
                            if not (folder / rel).exists():
                                return True
                return False
            except Exception:
                return True

        if data_templates != bundled_folder and _is_invalid_templates(data_templates) and (bundled_folder / "index.json").exists():
            _copytree(bundled_folder, data_templates)

        self.load_from_folder(data_templates)