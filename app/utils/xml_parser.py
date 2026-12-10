import re
from typing import List

def extract_tag(text: str, tag: str, default: str = "") -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else default

def extract_all_tags(text: str, tag: str) -> List[str]:
    return [
        m.strip()
        for m in re.findall(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL | re.IGNORECASE)
        if m.strip()
    ]
