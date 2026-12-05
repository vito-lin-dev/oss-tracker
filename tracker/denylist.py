"""檢查公開內容有沒有出現公司資訊。

清單放在 secret DENYLIST（一行一個字串），不放進 repo，否則清單本身就公開了。
命中時只回報位置，不印出命中的字串，避免寫進公開的 Actions log。
"""

import os
import sys


def load_terms():
    raw = os.environ.get("DENYLIST", "")
    return [line.strip().lower() for line in raw.splitlines() if line.strip()]


def find_hits(text, terms):
    """回傳命中的 (行號, 第幾個詞)，不回傳詞本身。"""
    hits = []
    for number, line in enumerate(text.splitlines(), start=1):
        lowered = line.lower()
        for index, term in enumerate(terms, start=1):
            if term in lowered:
                hits.append((number, index))
    return hits


def check_text(name, text, terms):
    hits = find_hits(text, terms)
    for line, index in hits:
        print(f"::error::{name} 第 {line} 行命中 DENYLIST 第 {index} 項")
    return not hits


def main(paths):
    terms = load_terms()
    if not terms:
        print("DENYLIST 未設定，略過檢查")
        return 0
    ok = True
    for path in paths:
        with open(path, encoding="utf-8") as f:
            ok = check_text(path, f.read(), terms) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
