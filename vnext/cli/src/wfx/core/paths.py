"""實體路徑上的儲存庫標記；只判檔案系統是否有標記，不判 Git 身分。"""
from pathlib import Path


def nearest_git_root(directory: Path) -> Path | None:
    """呼叫端提供已解析的實體目錄；無標記回 None，讀取錯誤交呼叫端診斷。"""
    for parent in (directory, *directory.parents):
        try:
            (parent / '.git').lstat()
        except FileNotFoundError:
            continue
        return parent
    return None
