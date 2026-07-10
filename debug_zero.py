"""
debug_zero.py
----------------
Module debug riêng cho ZERO. Chỉ cần import module này ở ĐẦU app.py
(trước mọi import khác) để:
  1. Ghi toàn bộ logging.* ra file (thay vì chỉ hiện trên console).
  2. Ép print() ở BẤT KỲ đâu trong toàn bộ chương trình (app.py, brain/*.py,
     db_helper.py, ...) cũng tự động ghi vào cùng file log.

Cách dùng trong app.py:

    import debug_logger  # phải nằm TRƯỚC các import khác (trừ os/sys nếu cần)
    logger = debug_logger.logger

    logger.info("App đã khởi động")
    print("Dòng print này cũng sẽ vào log")
"""

import os
import sys
import logging
import builtins

# ── Cấu hình đường dẫn log ───────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "data", "logs")
LOG_PATH = os.path.join(LOG_DIR, "debug_zero.log")

os.makedirs(LOG_DIR, exist_ok=True)

# ── Cấu hình logging ─────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8", mode="a"),
        logging.StreamHandler(sys.stdout),
    ],
    force=True,  # ghi đè config logging của các thư viện khác (chromadb, httpx...)
)

logger = logging.getLogger("zero")

# ── Ép print() ghi vào cùng file log ─────────────────────────────────────
_original_print = builtins.print

def _print_to_log(*args, **kwargs):
    kwargs.pop("file", None)
    kwargs.pop("flush", None)
    message = " ".join(str(a) for a in args)
    logger.info(message)

builtins.print = _print_to_log
