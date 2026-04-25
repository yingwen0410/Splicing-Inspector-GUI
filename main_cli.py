# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import sys
import shutil
import time

from PIL import Image

from utils import is_valid_order, normalize_code, next_log_path, write_log
from template_manager import TemplateDB
from vision import compare_images, overlay_text, draw_bboxes

APP_TITLE = "接料AI辨識"
PASSWORD = "J169"
PREFERRED_LOG_DIR = r"D:\\AI test"


def open_file(path: str) -> None:
    """Windows 以預設程式開啟檔案；其他平台忽略"""
    try:
        if sys.platform.startswith("win"):
            os.startfile(os.path.abspath(path))  # type: ignore[attr-defined]
    except Exception:
        pass


def input_with_timeout(prompt: str, timeout_sec: int = 300) -> str | None:
    """在純 CMD 下無法可靠做倒數讀取。
    這裡採用『顯示倒數提示 + 等待輸入』的折衷：
    - 若要真正超時中斷，請用 PowerShell Host 或改成 GUI。
    """
    print(prompt, end="", flush=True)
    try:
        return input().strip()
    except EOFError:
        return None


def input_password_masked(prompt: str = "請輸入密碼：") -> str:
    """Windows 使用 msvcrt 逐字遮罩；其他平台用 getpass。"""
    if sys.platform.startswith("win"):
        import msvcrt
        sys.stdout.write(prompt)
        sys.stdout.flush()
        buf: list[str] = []
        while True:
            ch = msvcrt.getwch()
            if ch in ("\r", "\n"):
                sys.stdout.write("\n")
                break
            if ch == "\b":
                if buf:
                    buf.pop()
                    sys.stdout.write("\b \b")
                    sys.stdout.flush()
                continue
            if ch == "\x03":
                raise KeyboardInterrupt
            buf.append(ch)
            sys.stdout.write("*")
            sys.stdout.flush()
        return "".join(buf)
    else:
        import getpass
        return getpass.getpass(prompt)


def ensure_db_path(default_db: str) -> str:
    """找範本資料庫：優先 runtime/current_template.xlsx，沒有則用同資料夾的。"""
    here = os.path.dirname(os.path.abspath(__file__))
    runtime_db = os.path.join(here, "runtime", "current_template.xlsx")
    if os.path.exists(runtime_db):
        return runtime_db
    local_db = os.path.join(here, default_db)
    if os.path.exists(local_db):
        return local_db
    return default_db


def load_db() -> TemplateDB:
    here = os.path.dirname(os.path.abspath(__file__))
    db_path = ensure_db_path("template.xlsx")
    assets_dir = os.path.join(here, "templates")
    return TemplateDB(db_path, assets_dir)


def result_output_paths(order_no: str, code: str, result: str, out_dir: str) -> tuple[str, str]:
    safe_code = code.replace("/", "_").replace("\\", "_")
    base = f"{order_no}_{safe_code}_{result}"
    out_img = os.path.join(out_dir, base + ".png")
    return out_img, base


def mode_recognize(db: TemplateDB) -> None:
    order = input_with_timeout("請輸入製令號碼: ")
    if not order:
        return
    if order.lower() in ("0", "exit"):
        return
    if not is_valid_order(order):
        print("製令格式錯誤，請重新輸入")
        return

    code_in = input_with_timeout("請輸入接料代碼: ")
    if not code_in:
        return
    if code_in.lower() in ("0", "exit"):
        return
    code = normalize_code(code_in)
    if not db.has_code(code):
        print("此代碼不存在，請確認!")
        return
    print("您輸入的代碼是 " + code)

    img_path = input_with_timeout("請輸入接料完成照片檔案路徑: ")
    if not img_path:
        return
    if img_path.lower() in ("0", "exit"):
        return
    img_path = img_path.strip('"')
    if not os.path.exists(img_path):
        print("找不到圖片路徑，請確認!")
        return

    tpl = db.get(code)
    up_img = Image.open(img_path).convert("RGB")
    tp_img = Image.open(tpl.image_path).convert("RGB")

    is_match, score, bboxes = compare_images(up_img, tp_img)
    if is_match:
        result = "Pass"
        out_img = overlay_text(up_img, "Pass", (0, 0, 255), 200)
    else:
        result = "NG"
        marked = draw_bboxes(up_img, bboxes, color=(255, 0, 0), width=10)
        out_img = overlay_text(marked, "NG", (255, 0, 0), 220)

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    os.makedirs(out_dir, exist_ok=True)
    out_img_path, _ = result_output_paths(order, code, result, out_dir)
    out_img.save(out_img_path)

    # log
    fallback_log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "log")
    log_path = next_log_path(order, PREFERRED_LOG_DIR, fallback_log_dir)
    write_log(log_path, order, code, result)

    print(f"\n辨識結果：{result}（SSIM={score:.3f}）")
    print(f"結果圖：{out_img_path}")
    open_file(out_img_path)

    if os.path.abspath(os.path.dirname(log_path)).lower() != os.path.abspath(PREFERRED_LOG_DIR).lower():
        print(f"⚠️ 無法寫入 {PREFERRED_LOG_DIR}，已改存到：{log_path}")
    else:
        print(f"log 已存檔：{log_path}")

    print("紀錄已經存檔")


def mode_query(db: TemplateDB) -> None:
    code_in = input_with_timeout("請輸入接料代碼: ")
    if not code_in:
        return
    if code_in.lower() in ("0", "exit"):
        return
    code = normalize_code(code_in)
    if not db.has_code(code):
        print("此代碼不存在，請確認!")
        return
    item = db.get(code)
    print(f"代碼：{code}")
    feats = item.features or ["（尚未建立特徵重點）"]
    print("特徵重點：")
    for f in feats:
        print("- " + f)
    print(f"範本圖片：{item.image_path}")
    open_file(item.image_path)


def menu_edit(db: TemplateDB) -> None:
    pw = input_password_masked("請輸入密碼（輸入以 * 顯示）: ")
    if pw in ("0", "exit"):
        return
    if pw != PASSWORD:
        print("密碼錯誤")
        return

    while True:
        print("\n編輯範本選單：")
        print("1) 新增範本樣板")
        print("2) 刪除範本樣板")
        print("3) 直接上傳新範本")
        print("4) 下載範本")
        print("0) 回到主選單")
        ch = (input("請選擇選項: ") or "").strip().lower()
        if ch in ("0", "exit"):
            return
        if ch == "1":
            code_in = input("新增接料代碼: ").strip()
            if not code_in:
                continue
            code = normalize_code(code_in)
            img_path = input("新增範本相片(路徑): ").strip().strip('"')
            if not os.path.exists(img_path):
                print("找不到圖片路徑")
                continue
            db.add_or_update(code, img_path, features=[])
            db.save()
            print("已新增/更新：" + code)
        elif ch == "2":
            code_in = input("欲刪除的接料代碼: ").strip()
            if not code_in:
                continue
            code = normalize_code(code_in)
            if not db.has_code(code):
                print("代碼不存在")
                continue
            yn = (input("確定刪除 y/n ? ") or "").strip().lower()
            if yn == "y":
                db.delete(code)
                db.save()
                print("已刪除：" + code)
            else:
                print("已取消")
        elif ch == "3":
            new_path = input("請輸入新的範本檔案路徑(.xlsx): ").strip().strip('"')
            if not os.path.exists(new_path):
                print("找不到檔案")
                continue
            here = os.path.dirname(os.path.abspath(__file__))
            runtime_dir = os.path.join(here, "runtime")
            os.makedirs(runtime_dir, exist_ok=True)
            dst = os.path.join(runtime_dir, "current_template.xlsx")
            shutil.copyfile(new_path, dst)
            db.reload_from(dst)
            print("已切換為新範本：" + dst)
        elif ch == "4":
            here = os.path.dirname(os.path.abspath(__file__))
            src = ensure_db_path("template.xlsx")
            out_dir = os.path.join(here, "output")
            os.makedirs(out_dir, exist_ok=True)
            dst = os.path.join(out_dir, "目前範本樣板.xlsx")
            shutil.copyfile(src, dst)
            print("已匯出：" + dst)
            open_file(dst)
        else:
            print("無效選項")


def mode_rules(db: TemplateDB) -> None:
    code_in = input_with_timeout("請輸入接料代碼(或直接 Enter 顯示全部): ")
    if code_in is None:
        return
    code_in = code_in.strip()
    if code_in.lower() in ("0", "exit"):
        return
    if code_in == "":
        for c in db.all_codes():
            item = db.get(c)
            feats = item.features or ["（尚未建立特徵重點）"]
            print(f"\n{c}：")
            for f in feats:
                print("- " + f)
        return

    code = normalize_code(code_in)
    if not db.has_code(code):
        print("此代碼不存在，請確認!")
        return
    item = db.get(code)
    feats = item.features or ["（尚未建立特徵重點）"]
    print(f"\n{code} 特徵規則：")
    for f in feats:
        print("- " + f)


def mode_show_all(db: TemplateDB) -> None:
    codes = db.all_codes()
    if not codes:
        print("（範本空）")
        return
    print("目前範本代碼：")
    for i, c in enumerate(codes, 1):
        print(f"{i}. {c}")
    sel = (input("輸入代碼可開啟圖片（直接 Enter 返回）: ") or "").strip()
    if not sel:
        return
    if sel.lower() in ("0", "exit"):
        return
    code = normalize_code(sel)
    if not db.has_code(code):
        print("代碼不存在")
        return
    item = db.get(code)
    print(f"開啟：{item.image_path}")
    open_file(item.image_path)


def run_loop() -> None:
    db = load_db()
    while True:
        cmd = (input("\n輸入 run 顯示主選單（或輸入 exit/0 退出）：") or "").strip().lower()
        if cmd in ("exit", "0"):
            print("已回到 0 選單")
            continue
        if cmd != "run":
            continue

        print("\n1. 辨識模式")
        print("2. 查詢模式")
        print("3. 編輯範本模式")
        print("4. 規則化/自動分類")
        print("5. 顯示目前範本樣板")
        choice = (input("請選擇選項: ") or "").strip().lower()
        if choice in ("0", "exit"):
            continue
        if choice == "1":
            mode_recognize(db)
        elif choice == "2":
            mode_query(db)
        elif choice == "3":
            menu_edit(db)
            # 可能切換範本後需重新載入
            db = load_db()
        elif choice == "4":
            mode_rules(db)
        elif choice == "5":
            mode_show_all(db)
        else:
            print("無效選項")


def main() -> None:
    print(f"{APP_TITLE} (Console)\n")
    try:
        run_loop()
    except KeyboardInterrupt:
        print("\n已中止")


if __name__ == "__main__":
    main()
