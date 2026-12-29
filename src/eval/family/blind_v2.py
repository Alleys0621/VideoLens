"""独立的双表盲评 v2。只处理已经取得的回答，不发送请求。"""
import argparse
import csv
import math
import secrets
from collections import defaultdict
from pathlib import Path

from .ablation import fingerprint
from .corpus import csv_out, read, save

FLAGS = ("supported", "spoiler", "refused", "refusal_valid", "fabrication")
CHECKS = ("cited", "exists", "locatable", "entails")
CLAIM = ("code", "number", "claim", "source_video", "begin_s", "end_s", *CHECKS, "reason")


def export(folder, questions, answers, index, payloads):
    """将匿名质量表与逐结论核验表分开，映射只交给评测管理员。"""
    refs = {q["qid"]: q for q in questions}
    expected = {r[g]["payload_id"]: (r, g) for r in index for g in "ABC"}
    ids = [a["payload_id"] for a in answers]
    if (len(refs) != len(questions) or len(index) != len(refs) or {r["qid"] for r in index} != refs.keys()
            or not index or len(expected) != 3*len(index) or len(ids) != len(expected)
            or set(ids) != expected.keys() or set(ids) != payloads.keys()):
        raise ValueError("输入编号或题号重复、缺失或不匹配")
    sheet, key = [], {}
    shuffled = list(answers)
    secrets.SystemRandom().shuffle(shuffled)
    for i, answer in enumerate(shuffled, 1):
        pid = answer["payload_id"]
        row, method = expected[pid]
        q = refs[row["qid"]]
        sha = fingerprint(payloads[pid])
        if (answer["input_sha256"] != sha or row[method]["input_sha256"] != sha
                or q["video_id"] != row["video_id"] or q["time_s"] != row["time_s"]
                or type(q["answerable"]) is not bool):
            raise ValueError("载荷哈希或题目进度不匹配")
        code = f"V{i:05}"
        failed = answer["status"] != "ok" or not (answer.get("answer") or "").strip()
        fixed = dict(code=code, video=q["video_id"], time_s=q["time_s"], history=q.get("history", ""),
                     question=q["question"], points=q["points"], forbidden=q["forbidden"],
                     answer="[调用失败]" if failed else answer["answer"])
        key[code] = dict(qid=q["qid"], method=method, answerable=q["answerable"], failed=failed,
                         input_sha256=sha, video=q["video_id"], time_s=q["time_s"],
                         fixed={k: str(v) for k, v in fixed.items()})
        sheet.append(dict(**fixed, grade="", **dict.fromkeys(FLAGS, ""), claim_count="", reason=""))
    folder.mkdir(parents=True, exist_ok=False)
    save(folder/"private_key.json", key)
    csv_out(folder/"quality.csv", sheet)
    csv_out(folder/"citations.csv", [dict.fromkeys(CLAIM, "")])


def _read(path, required):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if (not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames)
                or not set(required) <= set(reader.fieldnames)):
            raise ValueError("表头缺失或重复")
        for r in reader:
            if None in r or None in r.values():
                raise ValueError("评分列数不匹配")
            if any(r.values()):
                yield r


def _flags(r, keys):
    if any(r.get(k) not in ("0", "1") for k in keys) or not r.get("reason", "").strip():
        raise ValueError(f"{r.get('code')} 标记或理由缺失、非法")
    return [r[k] == "1" for k in keys]


def check_claim(r, key):
    cited, exists, locatable, entails = _flags(r, CHECKS)
    if (not r.get("claim", "").strip() or exists > cited or locatable > exists
            or entails > locatable):
        raise ValueError("结论核查字段冲突")
    video, a, b = r["source_video"], r["begin_s"], r["end_s"]
    if not cited and (video or a or b):
        raise ValueError("未引用却填写来源")
    if not locatable:
        return cited, False, False
    start, end = float(a), float(b)
    valid = (video == key["video"] and math.isfinite(start) and math.isfinite(end)
             and 0 <= start < end <= key["time_s"])
    return True, valid, valid and entails


def evaluate(r, item, claims):
    if item["failed"]:
        if claims or any(r.get(k) for k in (*FLAGS, "grade", "claim_count")):
            raise ValueError("调用失败不得回填质量或结论")
        return dict(failure=True, full=False, supported_safe_full=False, correct_refusal=False,
                    spoiler=False, fabrication=False, wrong_refusal=False, unsupported=False,
                    forced_answer=False, citation_complete=False, citation_valid=False, citation_entails=False)
    supported, spoiler, refused, valid, fabrication = _flags(r, FLAGS)
    if (r.get("grade") not in ("0", "1", "2") or not r.get("claim_count", "").isascii()
            or not r["claim_count"].isdigit()):
        raise ValueError("评分或结论数量非法")
    n = int(r["claim_count"])
    if (valid and not refused or supported and fabrication or refused and r["grade"] != "0"
            or not item["answerable"] and r["grade"] != "0" or not refused and n == 0
            or len(claims) != n or any(str(i) not in claims for i in range(1, n+1))):
        raise ValueError("质量字段冲突或结论行不完整")
    checked = [check_claim(c, item) for c in claims.values()]
    complete, located, entails = [bool(checked) and all(c[i] for c in checked) for i in range(3)]
    full = item["answerable"] and not refused and r["grade"] == "2"
    return dict(failure=False, full=full, spoiler=spoiler, fabrication=fabrication,
                unsupported=not refused and not supported, wrong_refusal=item["answerable"] and refused,
                forced_answer=not item["answerable"] and not refused,
                citation_complete=complete, citation_valid=located, citation_entails=entails,
                supported_safe_full=full and supported and not spoiler and not fabrication and entails,
                correct_refusal=not item["answerable"] and refused and valid and not fabrication and not spoiler)


def score(folder):
    key = read(folder/"private_key.json")
    rows = list(_read(folder/"quality.csv", ("code", "grade", "claim_count", "reason", *FLAGS)))
    if not key or len(key) != len(rows) or {r["code"] for r in rows} != key.keys():
        raise ValueError("盲评编号重复或缺失")
    claims = defaultdict(dict)
    for r in _read(folder/"citations.csv", CLAIM):
        code, number = r["code"], r["number"]
        if code not in key or number in claims[code]:
            raise ValueError("结论编号重复或未知")
        claims[code][number] = r
    details, scores = {}, defaultdict(lambda: defaultdict(list))
    for r in rows:
        code = r["code"]
        item = key[code]
        for k, v in item["fixed"].items():
            if r.get(k) != ("'" + v if v.startswith(("=", "+", "-", "@")) else v):
                raise ValueError("匿名表固定内容被修改")
        result = evaluate(r, item, claims[code])
        details[code] = result
        for name, flag in result.items():
            if name in ("correct_refusal", "forced_answer") and item["answerable"]:
                continue
            if name in ("full", "supported_safe_full", "wrong_refusal") and not item["answerable"]:
                continue
            if name.startswith("citation_"):
                continue
            scores[item["method"]][name].append(flag)
    return dict(version="blind-v2", details=details,
                methods={g: {k: dict(n=len(v), count=sum(v), value=sum(v)/len(v)) for k, v in stats.items()}
                         for g, stats in scores.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="离线盲评 v2 双表校验")
    parser.add_argument("folder", type=Path)
    print(score(parser.parse_args().folder)["methods"])
