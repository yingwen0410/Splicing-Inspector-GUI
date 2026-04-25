# -*- coding: utf-8 -*-
"""接料AI辨識 - Windows GUI (PySide6)

需求重點：
- Windows10/11 可執行（搭配 BUILD_EXE_NO_PYTHON.bat 產生 exe）
- 不使用 tkinter（避免部分 Windows 缺 tk）
- 辨識完成後 .log 存到 D:\AI test（無法寫入則落到 dist\logs）
"""

import os
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from template_manager import TemplateManager
from utils import is_valid_order, normalize_code, next_log_path, write_log
from vision import compare_images, overlay_text, draw_bboxes
from PIL import Image


APP_TITLE = "接料AI辨識"
PASSWORD = "J169"


def _resource_path(rel: str) -> str:
    """PyInstaller friendly path."""
    base = getattr(sys, "_MEIPASS", os.path.abspath(os.path.dirname(__file__)))
    return os.path.join(base, rel)


def _app_dir() -> str:
    """Directory next to the executable (or this script)."""
    if getattr(sys, "frozen", False):
        return str(Path(sys.executable).resolve().parent)
    return str(Path(__file__).resolve().parent)


def pil_to_qpixmap(im: Image.Image) -> QtGui.QPixmap:
    im = im.convert("RGB")
    data = im.tobytes("raw", "RGB")
    bytes_per_line = im.width * 3
    # QImage created from external memory (Python bytes) does NOT own the buffer.
    # If the buffer goes out of scope, Qt may render corrupted / distorted images.
    # Force a deep copy to make QImage own its memory.
    qimg = QtGui.QImage(data, im.width, im.height, bytes_per_line, QtGui.QImage.Format_RGB888).copy()
    return QtGui.QPixmap.fromImage(qimg)


class ImageView(QtWidgets.QLabel):
    def __init__(self):
        super().__init__()
        self.setAlignment(QtCore.Qt.AlignCenter)
        # Prevent the window/layout from expanding to the original pixmap size.
        # With large camera images, QLabel's default sizeHint would try to grow the
        # window beyond the screen. "Ignored" makes the label shrinkable and we
        # always scale the pixmap to the current widget size.
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored)
        self.setMinimumSize(1, 1)
        self.setMinimumHeight(360)
        self.setStyleSheet("background: #111; border: 1px solid #333;")
        self._pix = None

    def set_pixmap(self, pix: QtGui.QPixmap):
        self._pix = pix
        self._render()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._render()

    def _render(self):
        if not self._pix:
            return
        scaled = self._pix.scaled(self.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        self.setPixmap(scaled)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1100, 720)

        self.tm = TemplateManager(_resource_path("templates/index.json"))

        self.order_no = ""
        self.code = ""
        self.last_result = ""

        self.stack = QtWidgets.QStackedWidget()
        self.setCentralWidget(self.stack)

        self.page_menu = self._build_menu()
        self.page_recog = self._build_recog()
        self.page_query = self._build_query()
        self.page_edit_login = self._build_edit_login()
        self.page_edit_menu = self._build_edit_menu()
        self.page_rules = self._build_rules()
        self.page_showall = self._build_showall()

        for p in [self.page_menu, self.page_recog, self.page_query, self.page_edit_login,
                  self.page_edit_menu, self.page_rules, self.page_showall]:
            self.stack.addWidget(p)

        self.goto_menu()

    # ---------------- Navigation ----------------
    def goto_menu(self):
        self.stack.setCurrentWidget(self.page_menu)

    def goto_recog(self):
        self._recog_reset()
        self.stack.setCurrentWidget(self.page_recog)

    def goto_query(self):
        self._query_reset()
        self.stack.setCurrentWidget(self.page_query)

    def goto_edit_login(self):
        self.edit_pwd.setText("")
        self.edit_pwd.setFocus()
        self.stack.setCurrentWidget(self.page_edit_login)

    def goto_edit_menu(self):
        self.stack.setCurrentWidget(self.page_edit_menu)

    def goto_rules(self):
        self.stack.setCurrentWidget(self.page_rules)
        self._render_rules()

    def goto_showall(self):
        self.stack.setCurrentWidget(self.page_showall)
        self._render_showall()

    # ---------------- UI Builders ----------------
    def _build_menu(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        title = QtWidgets.QLabel("主選單")
        title.setStyleSheet("font-size: 28px; font-weight: 700;")
        lay.addWidget(title)
        lay.addSpacing(8)

        grid = QtWidgets.QGridLayout()
        lay.addLayout(grid)

        def btn(text, cb):
            b = QtWidgets.QPushButton(text)
            b.setMinimumHeight(52)
            b.clicked.connect(cb)
            b.setStyleSheet("font-size: 18px;")
            return b

        grid.addWidget(btn("1. 辨識模式", self.goto_recog), 0, 0)
        grid.addWidget(btn("2. 查詢模式", self.goto_query), 0, 1)
        grid.addWidget(btn("3. 編輯範本模式", self.goto_edit_login), 1, 0)
        grid.addWidget(btn("4. 規則化/自動分類", self.goto_rules), 1, 1)
        grid.addWidget(btn("5. 顯示目前範本樣板", self.goto_showall), 2, 0, 1, 2)

        lay.addStretch(1)

        note = QtWidgets.QLabel("提示：若要產生 exe，請執行 BUILD_EXE_NO_PYTHON.bat。")
        note.setStyleSheet("color:#666;")
        lay.addWidget(note)
        return w

    # -------- Recognition --------
    def _build_recog(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        header = QtWidgets.QHBoxLayout()
        back = QtWidgets.QPushButton("回主選單")
        back.clicked.connect(self.goto_menu)
        header.addWidget(back)
        self.recog_step = QtWidgets.QLabel("步驟 1/3")
        self.recog_step.setStyleSheet("font-size:16px; font-weight:600;")
        header.addWidget(self.recog_step)
        header.addStretch(1)
        lay.addLayout(header)

        form = QtWidgets.QFormLayout()
        self.in_order = QtWidgets.QLineEdit()
        self.in_order.setPlaceholderText("例如 5211-20251022001")
        self.in_code = QtWidgets.QLineEdit()
        self.in_code.setPlaceholderText("例如 BS-03")
        form.addRow("製令號碼", self.in_order)
        form.addRow("接料代碼", self.in_code)
        lay.addLayout(form)

        btns = QtWidgets.QHBoxLayout()
        self.btn_order_ok = QtWidgets.QPushButton("確認製令")
        self.btn_order_ok.clicked.connect(self._recog_confirm_order)
        self.btn_code_ok = QtWidgets.QPushButton("確認代碼")
        self.btn_code_ok.clicked.connect(self._recog_confirm_code)
        self.btn_pick_img = QtWidgets.QPushButton("上傳照片並辨識")
        self.btn_pick_img.clicked.connect(self._recog_pick_and_run)
        btns.addWidget(self.btn_order_ok)
        btns.addWidget(self.btn_code_ok)
        btns.addWidget(self.btn_pick_img)
        lay.addLayout(btns)

        self.recog_msg = QtWidgets.QLabel("")
        self.recog_msg.setStyleSheet("color:#b00; font-weight:600;")
        lay.addWidget(self.recog_msg)

        views = QtWidgets.QSplitter()
        views.setOrientation(QtCore.Qt.Horizontal)
        self.view_template = ImageView()
        self.view_result = ImageView()
        views.addWidget(self.view_template)
        views.addWidget(self.view_result)
        views.setSizes([520, 520])
        lay.addWidget(views, 1)

        return w

    def _recog_reset(self):
        self.order_no = ""
        self.code = ""
        self.last_result = ""
        self.in_order.setText("")
        self.in_code.setText("")
        self.in_code.setEnabled(False)
        self.btn_code_ok.setEnabled(False)
        self.btn_pick_img.setEnabled(False)
        self.view_template.setText("範本圖片")
        self.view_result.setText("結果圖片")
        self.recog_msg.setStyleSheet("color:#b00; font-weight:600;")
        self.recog_msg.setText("")
        self.recog_step.setText("步驟 1/3")
        self.in_order.setFocus()

    def _recog_confirm_order(self):
        s = (self.in_order.text() or "").strip()
        if not is_valid_order(s):
            self.recog_msg.setText("製令格式錯誤，請重新輸入")
            self.in_order.setFocus()
            return
        self.order_no = s
        self.recog_msg.setText("")
        self.recog_step.setText("步驟 2/3")
        self.in_code.setEnabled(True)
        self.btn_code_ok.setEnabled(True)
        self.in_code.setFocus()

    def _recog_confirm_code(self):
        code = normalize_code(self.in_code.text())
        if code not in self.tm.items:
            self.recog_msg.setText("此代碼不存在，請確認!")
            self.in_code.setFocus()
            return
        self.code = code
        self.recog_msg.setText(f"您輸入的代碼是 {code}")
        self.recog_step.setText("步驟 3/3")
        self.btn_pick_img.setEnabled(True)

        # show template image
        tpl_path = str(self.tm.items[code].image_path)
        tpl = Image.open(tpl_path)
        self.view_template.set_pixmap(pil_to_qpixmap(tpl))

    def _recog_pick_and_run(self):
        if not self.order_no or not self.code:
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "選擇照片", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        upload = Image.open(path)
        tpl_path = str(self.tm.items[self.code].image_path)
        template = Image.open(tpl_path)

        ok, score, bboxes = compare_images(upload, template)
        if ok:
            out = overlay_text(upload, "Pass", (0, 0, 255), 120)
            self.last_result = "Pass"
        else:
            out = draw_bboxes(upload, bboxes, color=(255, 0, 0), width=12)
            out = overlay_text(out, "NG", (255, 0, 0), 120)
            self.last_result = "NG"

        self.view_result.set_pixmap(pil_to_qpixmap(out))

        # write log
        # Requirement: save .log to D:\AI test\log
        preferred = r"D:\AI test\log"
        fallback = str(Path(_app_dir()) / "log")

        # Use a predictable name and avoid overwriting:
        # next_log_path will append "-0.log", "-1.log"...
        log_key = f"{self.order_no}_{self.code}"
        log_path = next_log_path(log_key, preferred, fallback)
        try:
            write_log(log_path, self.order_no, self.code, self.last_result)
        except Exception as e:
            self.recog_msg.setStyleSheet("color:#a00; font-weight:700;")
            self.recog_msg.setText(f"寫入LOG失敗：{e}\n(目標路徑：{log_path})")
            return

        self.recog_msg.setStyleSheet("color:#0a0; font-weight:700;")
        self.recog_msg.setText(f"紀錄已經存檔：{log_path}")
        # 保留在同一視窗顯示結果，使用者可自行按「回主選單」
        

    # -------- Query --------
    def _build_query(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        header = QtWidgets.QHBoxLayout()
        back = QtWidgets.QPushButton("回主選單")
        back.clicked.connect(self.goto_menu)
        header.addWidget(back)
        header.addWidget(QtWidgets.QLabel("查詢模式"))
        header.addStretch(1)
        lay.addLayout(header)

        h2 = QtWidgets.QHBoxLayout()
        self.q_code = QtWidgets.QLineEdit()
        self.q_code.setPlaceholderText("請輸入接料代碼，例如 BS-03")
        self.q_btn = QtWidgets.QPushButton("查詢")
        self.q_btn.clicked.connect(self._query_run)
        h2.addWidget(self.q_code, 1)
        h2.addWidget(self.q_btn)
        lay.addLayout(h2)

        self.q_msg = QtWidgets.QLabel("")
        self.q_msg.setStyleSheet("color:#b00; font-weight:600;")
        lay.addWidget(self.q_msg)

        self.q_view = ImageView()
        lay.addWidget(self.q_view, 1)
        self.q_feat = QtWidgets.QTextEdit()
        self.q_feat.setReadOnly(True)
        self.q_feat.setPlaceholderText("特徵重點（目前先顯示：膠帶/條數/位置等，後續可在範本中補上 features）")
        lay.addWidget(self.q_feat)

        return w

    def _query_reset(self):
        self.q_code.setText("")
        self.q_msg.setText("")
        self.q_view.setText("範本圖片")
        self.q_feat.setText("")
        self.q_code.setFocus()

    def _query_run(self):
        code = normalize_code(self.q_code.text())
        if code not in self.tm.items:
            self.q_msg.setText("此代碼不存在，請確認!")
            return
        self.q_msg.setText("")
        tpl_path = str(self.tm.items[code].image_path)
        tpl = Image.open(tpl_path)
        self.q_view.set_pixmap(pil_to_qpixmap(tpl))

        feats = getattr(self.tm.items[code], "features", None) or []
        if feats:
            self.q_feat.setText("\n".join([f"- {x}" for x in feats]))
        else:
            self.q_feat.setText("- （尚未建立特徵文字）\n- 建議：膠帶條數/顏色/位置、圓形有無、間距等")

    # -------- Edit Templates --------
    def _build_edit_login(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        back = QtWidgets.QPushButton("回主選單")
        back.clicked.connect(self.goto_menu)
        lay.addWidget(back)

        lab = QtWidgets.QLabel("編輯範本模式 - 請輸入密碼")
        lab.setStyleSheet("font-size: 20px; font-weight:700;")
        lay.addWidget(lab)

        self.edit_pwd = QtWidgets.QLineEdit()
        self.edit_pwd.setEchoMode(QtWidgets.QLineEdit.Password)  # 不顯示明碼
        self.edit_pwd.setPlaceholderText("請輸入密碼")
        lay.addWidget(self.edit_pwd)

        self.edit_msg = QtWidgets.QLabel("")
        self.edit_msg.setStyleSheet("color:#b00; font-weight:600;")
        lay.addWidget(self.edit_msg)

        btn = QtWidgets.QPushButton("登入")
        btn.clicked.connect(self._edit_login)
        lay.addWidget(btn)

        lay.addStretch(1)
        self._pwd_fail = 0
        return w

    def _edit_login(self):
        if self.edit_pwd.text() == PASSWORD:
            self._pwd_fail = 0
            self.edit_msg.setText("")
            self.goto_edit_menu()
        else:
            self._pwd_fail += 1
            self.edit_msg.setText("密碼錯誤")
            self.edit_pwd.setText("")
            self.edit_pwd.setFocus()
            if self._pwd_fail >= 5:
                self._pwd_fail = 0
                self.goto_menu()

    def _build_edit_menu(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        back = QtWidgets.QPushButton("回主選單")
        back.clicked.connect(self.goto_menu)
        lay.addWidget(back)

        lab = QtWidgets.QLabel("編輯範本功能")
        lab.setStyleSheet("font-size: 22px; font-weight:700;")
        lay.addWidget(lab)

        btn_add = QtWidgets.QPushButton("1) 新增範本樣板")
        btn_del = QtWidgets.QPushButton("2) 刪除範本樣板")
        btn_up = QtWidgets.QPushButton("3) 直接上傳新範本")
        btn_dl = QtWidgets.QPushButton("4) 下載目前範本")

        for b in [btn_add, btn_del, btn_up, btn_dl]:
            b.setMinimumHeight(48)
            b.setStyleSheet("font-size:18px;")
            lay.addWidget(b)

        btn_add.clicked.connect(self._edit_add)
        btn_del.clicked.connect(self._edit_delete)
        btn_up.clicked.connect(self._edit_upload_new)
        btn_dl.clicked.connect(self._edit_download)

        lay.addStretch(1)
        return w

    def _edit_add(self):
        code, ok = QtWidgets.QInputDialog.getText(self, "新增接料代碼", "請輸入要新增的接料代碼：")
        if not ok:
            return
        code = normalize_code(code)
        if not code:
            return
        img_path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "選擇範本相片", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if not img_path:
            return
        # copy into templates/images
        ext = os.path.splitext(img_path)[1].lower() or ".jpg"
        dest_rel = f"templates/images/{code}{ext}"
        dest_abs = _resource_path(dest_rel)
        os.makedirs(os.path.dirname(dest_abs), exist_ok=True)
        with open(img_path, "rb") as r, open(dest_abs, "wb") as w:
            w.write(r.read())
        self.tm.items[code] = {"image": dest_rel.replace("\\", "/"), "features": []}
        self.tm.save()
        QtWidgets.QMessageBox.information(self, "完成", f"已新增 {code}")

    def _edit_delete(self):
        code, ok = QtWidgets.QInputDialog.getText(self, "刪除代碼", "欲刪除的接料代碼：")
        if not ok:
            return
        code = normalize_code(code)
        if code not in self.tm.items:
            QtWidgets.QMessageBox.warning(self, "錯誤", "代碼不存在")
            return
        y = QtWidgets.QMessageBox.question(self, "確認", "確定刪除 y/n ?", QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        if y != QtWidgets.QMessageBox.Yes:
            self.goto_menu()
            return
        # remove image file if exists
        try:
            img_abs = str(self.tm.items[code].image_path)
            if os.path.exists(img_abs):
                os.remove(img_abs)
        except Exception:
            pass
        del self.tm.items[code]
        self.tm.save()
        QtWidgets.QMessageBox.information(self, "完成", f"已刪除 {code}")

    def _edit_upload_new(self):
        xlsx, _ = QtWidgets.QFileDialog.getOpenFileName(self, "選擇新的範本檔", "", "Excel (*.xlsx)")
        if not xlsx:
            return
        # 直接用 TemplateManager 的 import_from_xlsx
        self.tm.import_from_xlsx(xlsx, templates_dir=_resource_path("templates"))
        QtWidgets.QMessageBox.information(self, "完成", "已改用新的範本")

    def _edit_download(self):
        # export xlsx to user selected location
        save, _ = QtWidgets.QFileDialog.getSaveFileName(self, "儲存範本", "目前範本樣板.xlsx", "Excel (*.xlsx)")
        if not save:
            return
        self.tm.export_to_xlsx(save, templates_dir=_resource_path("templates"))
        QtWidgets.QMessageBox.information(self, "完成", f"已輸出：{save}")

    # -------- Rules --------
    def _build_rules(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        back = QtWidgets.QPushButton("回主選單")
        back.clicked.connect(self.goto_menu)
        lay.addWidget(back)
        lab = QtWidgets.QLabel("規則化/自動分類")
        lab.setStyleSheet("font-size:22px; font-weight:700;")
        lay.addWidget(lab)
        self.rules_text = QtWidgets.QTextEdit()
        self.rules_text.setReadOnly(True)
        lay.addWidget(self.rules_text, 1)
        return w

    def _render_rules(self):
        lines = []
        for code, item in sorted(self.tm.items.items()):
            lines.append(f"【{code}】")
            feats = getattr(item, "features", None) or []
            if feats:
                lines.extend([f"- {x}" for x in feats])
            else:
                lines.append("- （尚未建立特徵文字）")
            lines.append("")
        self.rules_text.setText("\n".join(lines).strip())

    # -------- Show All --------
    def _build_showall(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        back = QtWidgets.QPushButton("回主選單")
        back.clicked.connect(self.goto_menu)
        lay.addWidget(back)
        lab = QtWidgets.QLabel("目前範本樣板")
        lab.setStyleSheet("font-size:22px; font-weight:700;")
        lay.addWidget(lab)

        self.show_scroll = QtWidgets.QScrollArea()
        self.show_scroll.setWidgetResizable(True)
        lay.addWidget(self.show_scroll, 1)
        return w

    def _render_showall(self):
        cont = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(cont)
        for code, info in sorted(self.tm.items.items()):
            card = QtWidgets.QGroupBox(code)
            cl = QtWidgets.QVBoxLayout(card)
            iv = ImageView()
            try:
                tpl_path = str(info.image_path)
                tpl = Image.open(tpl_path)
                iv.set_pixmap(pil_to_qpixmap(tpl))
            except Exception:
                iv.setText("無法載入圖片")
            cl.addWidget(iv)
            v.addWidget(card)
        v.addStretch(1)
        self.show_scroll.setWidget(cont)


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()