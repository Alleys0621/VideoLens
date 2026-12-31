"""time-v2：只提取时间候选，点与人工定位区间分开保存。"""
import math
import re

NUM = r"\d+(?:\.\d+)?"
ATOM = rf"(?:\d+(?:[:：]\d+){{1,2}}(?:\.\d+)?(?:\s*秒|\s*s)?|\d+分(?:钟|{NUM}秒)|{NUM}\s*(?:秒钟?|s))"
TOKEN = re.compile(rf"(?<![a-zA-Z0-9_.])(?<!\d[:：])(?P<a>(?:[-−负]\s*)?(?:{ATOM}|{NUM}(?=\s*[-–—~至到])))"
                   rf"(?:\s*[-–—~至到]\s*(?P<b>[-−负]?{ATOM}))?", re.I)


def seconds(text):
    clean = re.sub(r"(秒钟?|s|钟)$", "", text.strip(), flags=re.I).strip()
    if clean.startswith(("-", "−", "负")):
        raise ValueError("负数")
    if "分" in clean:
        a, b = clean.split("分")
        if float(b or 0) >= 60:
            raise ValueError("秒位越界")
        return int(a)*60 + float(b or 0)
    parts = [float(x) for x in clean.replace("：", ":").split(":")]
    if any(x >= 60 for x in parts[1:]) or not all(map(math.isfinite, parts)):
        raise ValueError("时间格式异常")
    return sum(n * 60**i for i, n in enumerate(reversed(parts)))


def extract(text, limit, spans=()):
    plain = text.replace("*", "")
    rows = []
    for match in TOKEN.finditer(plain):
        a, b = match.groups()
        left = plain[max(0, match.start()-16):match.start()].rstrip()
        right = plain[match.end():match.end()+6]
        kind = "区间" if b else "时间点"
        row = dict(raw=match[0].strip(), offset=match.start(), review="待核验",
                   format="时钟" if re.search("[:：]", match[0]) else "分秒" if "分" in match[0] else "秒")
        try:
            start, end = seconds(a), seconds(b or a)
            if start > end or (b and start == end):
                raise ValueError("区间无效")
        except ValueError as exc:
            rows.append(dict(row, kind="非法", reason=str(exc)))
            continue
        if re.search(r"(?:进度|播放到|已播|截至)(?:为|是|到)?[：:\s]*$", left):
            kind = "播放进度"
        elif (re.search(r"(?:等|用时|持续|耗时|长达|时长|过|花|停留|用了|间隔|大约等)(?:了|约|为)?$", left)
              or right.startswith(("后", "前", "之内", "以内", "左右的时间")) or "分钟" in a or "秒钟" in a):
            kind = "持续时间"
        elif re.search(r"(?:并非|不是|不在|没有|排除|非|未在|并不在)[在第约\s]*$", left):
            kind = "否定"
        elif not b and not (re.search(r"(?:第|在|时间戳|原片|定位|时间|片段|约|[\[【(（])[：:\s]*$", left)
                             or row["format"] != "秒"):
            kind = "不确定"
        row.update(kind=kind, start=start, end=end if b else None)
        if kind in ("时间点", "区间"):
            row["visible"] = end <= limit
            row["contained"] = any(lo <= start <= end <= hi for lo, hi in spans)
        rows.append(row)
    return rows
