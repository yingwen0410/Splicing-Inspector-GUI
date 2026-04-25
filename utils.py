# -*- coding: utf-8 -*-
import os, re, datetime

ORDER_RE = re.compile(r"^\d{4}-\d{11}$")

def is_valid_order(s: str) -> bool:
    return bool(ORDER_RE.match((s or "").strip()))

def normalize_code(code: str) -> str:
    return (code or "").strip().upper()

def now_tw_str() -> str:
    """Return local time string. Avoid ZoneInfo dependency in embedded Python."""
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
def ensure_dir(p: str) -> None:
    os.makedirs(p, exist_ok=True)

def next_log_path(order_no: str, code: str, preferred_dir: str, fallback_dir: str) -> str:
    """Return an available *.log path.

    - First try preferred_dir (required folder).
    - If not writable, fall back to fallback_dir (next to exe).
    """

    # Normalise the preferred path because users may create folder with different case.
    preferred_dir = os.path.normpath(preferred_dir)
    fallback_dir = os.path.normpath(fallback_dir)

    for base in [preferred_dir, fallback_dir]:
        try:
            ensure_dir(base)
            test = os.path.join(base, ".__writetest")
            with open(test, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(test)
            # Normalize code for filename (e.g. bs-03 -> BS-03)
            code_norm = (code or "").strip()
            code_norm = code_norm.upper()
            i = 0
            while True:
                # Match original CLI naming: <order>_<CODE>-<idx>.log
                p = os.path.join(base, f"{order_no}_{code_norm}-{i}.log")
                if not os.path.exists(p):
                    return p
                i += 1
        except Exception:
            continue
    ensure_dir(fallback_dir)
    code_norm = (code or "").strip().upper()
    i = 0
    while True:
        p = os.path.join(fallback_dir, f"{order_no}_{code_norm}-{i}.log")
        if not os.path.exists(p):
            return p
        i += 1

def write_log(path: str, order_no: str, code: str, result: str) -> None:
    content = "\n".join([
        now_tw_str(),
        f"製令號碼:{order_no}",
        f"接料代碼:{code}",
        f"辨識結果:{result}",
    ]) + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def safe_write_log(preferred_dir: str, fallback_dir: str, order_no: str, code: str, result: str) -> tuple[str, str]:
    """Write log to preferred_dir if possible.

    Returns (log_path, "") on success, or (log_path, error_message) if it had to fall back.
    """
    # Keep user's requirement path. If they pass D:\AI test, we will use D:\AI test\log.
    preferred_dir = os.path.normpath(preferred_dir)
    fallback_dir = os.path.normpath(fallback_dir)

    # Ensure preferred ends with "log".
    if os.path.basename(preferred_dir).lower() != "log":
        preferred_dir = os.path.join(preferred_dir, "log")

    # Ensure order_no safe.
    order_no = (order_no or "").strip()
    code = (code or "").strip()

    p = next_log_path(order_no, code, preferred_dir, fallback_dir)
    try:
        write_log(p, order_no, code, result)
        # If preferred_dir was not used, return warning.
        if os.path.commonpath([os.path.abspath(p), os.path.abspath(preferred_dir)]) != os.path.abspath(preferred_dir):
            return p, f"無法寫入指定資料夾：{preferred_dir}，已改存至：{fallback_dir}"
        return p, ""
    except Exception as e:
        # Last resort: fallback
        q = next_log_path(order_no, code, fallback_dir, fallback_dir)
        write_log(q, order_no, code, result)
        return q, f"寫入指定資料夾失敗，已改存至：{q}（原因：{e}）"