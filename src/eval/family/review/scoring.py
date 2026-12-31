"""评委记录校验、不可变快照和独立的 R1 副本导出。"""
from collections import Counter
from itertools import product

from .. import blind_v2 as v, pilot
from ..ablation import fingerprint
from ..corpus import read, save, csv_out
from .audit import check, fresh
from .packs import DIAG, LABEL, create, export_extra, load


def spans(values, limit):
    check(isinstance(values, list) and values, "请填写定位区间")
    for pair in values:
        check(isinstance(pair,list) and len(pair) == 2 and 0 <= float(pair[0]) < float(pair[1]) <= limit,
              "定位区间无效或超出进度")


def quality(item, d):
    meta = item["meta"]
    row = dict(meta["fixed"], grade="", claim_count="", reason="", **dict.fromkeys(v.FLAGS, ""))
    claims = {}
    if meta["failed"]:
        check(not d.get("claims") and not any(d.get(k) for k in ("grade", *v.FLAGS)), "失败记录禁止评分")
    else:
        row.update({k: d[k] for k in ("grade", *v.FLAGS, "reason")})
        row["claim_count"] = str(len(d["claims"]))
        for n, c in enumerate(d["claims"], 1):
            raw = c["spans"]
            if c["locatable"] == "1":
                spans(raw, item["limit"])
            else:
                check(not raw, "未定位时请清除定位区间")
            check(bool(c.get("original","").strip()) == (c["cited"]=="1"), "请核对回答中的原引用")
            a, b = raw[0] if raw else ("", "")
            claims[str(n)] = dict(code=item["uid"], number=str(n), claim=c["claim"], reason=c["reason"],
                                  source_video=item["video"] if raw else "", begin_s=str(a), end_s=str(b),
                                  **{k: c[k] for k in v.CHECKS})
    result = v.evaluate(row, meta, claims)
    return row, claims, result


def validate(item, d):
    check(isinstance(d, dict) and d.get("status") in ("未完成", "待裁决", "已完成"), "状态无效")
    if d["status"] == "未完成":
        return
    if item["kind"] == "quality" and item["meta"]["failed"] and d["status"] == "已完成":
        quality(item, d)
        return
    check(d["reason"].strip(), "请填写判断依据")
    if d["status"] == "待裁决":
        return
    kind = item["kind"]
    if kind == "quality":
        quality(item, d)
    elif kind == "diagnostic":
        v._flags(d, DIAG)
        check(not item["points"] or d["points"], "请拆分必答点")
        check(len({p["text"].strip() for p in d["points"]}) == len(d["points"]), "必答点重复")
        for pt in d["points"]:
            check(pt["text"].strip() and pt["supported"] in ("0","1"), "必答点缺失")
    elif kind == "pair":
        check(d["same"] in ("0", "1", "部分"), "请选择语义一致性")
    elif kind == "label":
        check(all(d[k].strip() for k in LABEL), "裁决信息不完整")
        spans(d["spans"], item["limit"])
    elif kind == "author":
        check(d["question"].strip() and d["version"].strip(), "请填写问题和版本")
        if item["question"] == "不可答":
            check(d["forbidden"].strip(), "不可答须说明原因")
        else:
            check(d["points"], "请拆分必答点")
            for pt in d["points"]:
                check(pt["text"].strip() and pt["group"].strip(), "必答点和等价组不能为空")
                spans(pt["spans"], item["limit"])


def draft(folder, code):
    path = folder/"drafts"/(code+".json")
    if not path.exists():
        return dict(revision=0, status="未完成")
    data = read(path)
    check(data["code"] == code and data["hash"] == fingerprint([code,data["body"]]), "记录错配")
    return data["body"]


def edit(folder, tasks, code, data):
    check(code in tasks and not (folder/"locked.json").exists(), "未知记录或评分已锁定")
    check(data["revision"] == draft(folder, code)["revision"], "版本冲突，请刷新后重新核对")
    validate(tasks[code], data)
    body = dict(data, revision=data["revision"]+1)
    pilot.atomic(folder/"drafts"/(code+".json"), dict(code=code, body=body, hash=fingerprint([code,body])))
    return body


def snapshot(folder, lock=False):
    tasks = load(folder)
    rows = {code:draft(folder, code) for code in tasks}
    binding = fingerprint([tasks, rows])
    target = folder/"locked.json"
    if target.exists():
        check(read(target)["binding"] == binding, "锁定后数据变更")
    if lock:
        for k, d in rows.items():
            check(d["status"] == "已完成", "有未完成或待裁决记录")
            validate(tasks[k], d)
        point_sets = {}
        for k,t in tasks.items():
            if t["kind"] == "diagnostic":
                names = sorted(p["text"].strip() for p in rows[k]["points"])
                check(point_sets.setdefault(t["qid"], names) == names, "同题必答点拆分不一致，须核对")
        if not target.exists():
            save(target, dict(binding=binding))
    return tasks, rows


def ratio(flags):
    seq = list(flags)
    valid = [x for x in seq if x is not None]
    return dict(count=sum(valid), n=len(valid), missing=len(seq)-len(valid),
                value=sum(valid)/len(valid) if valid else None)


def metrics(items):
    ok = [(task,d) for task,d in items if d["status"]=="已完成"]
    result = dict(total=len(items), missing=len(items)-len(ok))
    if not ok:
        return result
    kind = ok[0][0]["kind"]
    if kind == "diagnostic":
        result.update({k:ratio(d[k]=="1" for _,d in ok) for k in DIAG})
        result["coverage"] = ratio(pt["supported"]=="1" for _,d in ok for pt in d["points"])
        points = {}
        for t,d in ok:
            for pt in d["points"]:
                name = t["qid"] + "/" + pt["text"].strip()
                points.setdefault(name,[]).append(pt["supported"]=="1")
        result["by_point"] = {k:ratio(v) for k,v in points.items()}
    elif kind == "quality":
        scored = [(t,quality(t,d)[2]) for t,d in ok]
        for field in scored[0][1]:
            def eligible(t):
                if field in ("full","supported_safe_full","wrong_refusal"):
                    return t["meta"]["answerable"]
                if field in ("correct_refusal","forced_answer"):
                    return not t["meta"]["answerable"]
                return True
            result[field] = ratio(None if s["failure"] and field in ("spoiler","fabrication","unsupported")
                                  else s[field] for t,s in scored if eligible(t))
        for field in v.CHECKS:
            result["claims_"+field] = ratio(c[field]=="1" for _,d in ok for c in d.get("claims", []))
    elif kind == "pair":
        result["same"] = dict(Counter(d["same"] for _,d in ok))
    return result


def report(items):
    common = {t["qid"] for t,_ in items if t.get("finish")=="length"}
    output = {}
    for group in ("all","A","B","C"):
        selected = [(t,d) for t,d in items if group=="all" or t.get("meta",{}).get("method")==group]
        for name, subset in (("original",selected), ("exclude",[(t,d) for t,d in selected if not t.get("contested")])):
            for kind in ("all","stop","length","common"):
                part = [(t,d) for t,d in subset if kind=="all" or t.get("finish")==kind or
                        (kind=="common" and t["qid"] not in common)]
                if part:
                    output["/".join([group,name,kind])] = metrics(part)
    return output


def export(folder):
    check(not (folder/"merge.json").exists(), "请先合并裁决，避免仅统计分歧子集")
    tasks, rows = snapshot(folder)
    out = fresh("export")
    kind = next(iter(tasks.values()))["kind"]
    save(out/"extended.json", rows)
    save(out/"source.json", dict(folder=folder.name, binding=fingerprint([tasks,rows])))
    locked = (folder/"locked.json").exists()
    if locked:
        save(out/"statistics.json", report([(t,rows[k]) for k,t in tasks.items()]))
    if kind != "quality":
        if kind == "pair":
            save(out/"order.json",read(folder/"order.json"))
        export_extra(out,tasks,rows)
        return out
    multi = [k for k,d in rows.items() if any(len(c["spans"])>1 for c in d.get("claims", []))]
    save(out/"compatibility.json",dict(multi=multi, locked=locked, r1_available=locked and not multi))
    if multi or not locked:
        return out
    key, quality_rows, citations = {}, [], []
    for k,t in tasks.items():
        row, claims, _ = quality(t,rows[k])
        quality_rows.append(row)
        citations.extend(claims.values())
        key[t["uid"]] = t["meta"]
    save(out/"private_key.json", key)
    save(out/"private_binding.json", dict(manifest_sha256=pilot.PIN, condition="natural",
                                         binding_sha256=fingerprint([pilot.PIN,"natural",key])))
    csv_out(out/"quality.csv",quality_rows)
    csv_out(out/"citations.csv",citations or [dict.fromkeys(v.CLAIM,"")])
    legacy = v.score(out)
    legacy["notice"] = "R1 原值保留失败占位。安全性观察请用 statistics.json，其中占位记为缺失。"
    save(out/"strict.json",legacy)
    return out

def agreement(pairs, weighted=False):
    valid = [(a,b) for a,b in pairs if a is not None and b is not None]
    n = len(valid)
    levels = sorted({v for pair in valid for v in pair})
    matrix = Counter(valid)
    result = dict(agreement=ratio(a==b if a is not None and b is not None else None for a,b in pairs),
                  matrix={a:{b:matrix[a,b] for b in levels} for a in levels}, kappa=None)
    if n < 2 or any(len(set(col)) < 2 for col in zip(*valid)):
        return dict(result, reason="配对数不足或评分类别恒定")
    left, right = map(Counter, zip(*valid))
    def distance(a,b):
        return abs(int(a)-int(b)) if weighted else int(a!=b)
    observed = sum(distance(a,b) for a,b in valid)/n
    expected = sum(distance(a,b)*left[a]*right[b] for a,b in product(levels,repeat=2))/n**2
    if not expected:
        return dict(result, reason="期望分歧为零")
    return dict(result,kappa=1-observed/expected)


def compare(left, right, repeat=False):
    def unpack(folder):
        tasks, rows = snapshot(folder)
        check((folder/"locked.json").exists(), "须先锁定两个副本")
        result = {t["uid"]:(t,rows[k]) for k,t in tasks.items()}
        check(len(result)==len(tasks), "重复编号")
        return result
    a,b = unpack(left),unpack(right)
    check(left.resolve()!=right.resolve() and (a.keys()==b.keys() or repeat and b.keys()<=a.keys()), "副本或编号错误")
    check(all(a[k][0]==b[k][0] for k in b), "副本来源不一致")
    out = fresh("agreement")
    fields = ("grade", *v.FLAGS, *DIAG, "same")
    values = {field:agreement([(a[k][1].get(field) or None,b[k][1].get(field) or None) for k in b],
                              field=="grade") for field in set(fields) if any(field in a[k][1] for k in b)}
    if next(iter(b.values()))[0]["kind"]=="diagnostic":
        pairs = []
        for k in b:
            x,y = [{p["text"].strip():p["supported"] for p in src[k][1]["points"]} for src in (a,b)]
            pairs.extend((x.get(name), y.get(name)) for name in x.keys()|y.keys())
        values["point_supported"] = agreement(pairs)
    if next(iter(b.values()))[0]["kind"]=="quality":
        for flag in ("citation_complete","citation_valid","citation_entails"):
            values[flag] = agreement([tuple(None if src[k][0]["meta"]["failed"]
                                            else str(int(quality(*src[k])[2][flag])) for src in (a,b)) for k in b])
    conflicts = []
    for k in b:
        da,db = a[k][1],b[k][1]
        changed = [x for x in da.keys()|db.keys() if x not in ("reason","revision") and da.get(x)!=db.get(x)]
        if changed:
            conflicts.append(dict(uid=k, fields=sorted(changed), first=da, second=db))
    save(out/"agreement.json",dict(n=len(b), repeat=repeat, metrics=values))
    save(out/"disputes.json",conflicts)
    # 裁决副本不向浏览器传递原评委评分。
    if conflicts:
        disputed = {c["uid"] for c in conflicts}
        target = create([a[k][0] for k in sorted(disputed)], read(left/"private.json")["source"],"resolution")
        save(target/"merge.json",dict(left=left.name, right=right.name, disputed=sorted(disputed),
                                      sources=fingerprint([a,b])))
        save(out/"resolution.json",dict(folder=target.name))
    return out


def merge(folder):
    data = read(folder/"merge.json")
    items, rows = snapshot(folder)
    check((folder/"locked.json").exists(), "裁决尚未锁定")
    resolved = {item["uid"]:(item,rows[k]) for k,item in items.items()}
    check(sorted(resolved)==data["disputed"], "漏裁决")
    first = folder.parent/data["left"]
    check(first.resolve().parent == folder.parent.resolve() and (first/"locked.json").exists(), "来源未锁定")
    originals, ratings = snapshot(first)
    second = folder.parent/data["right"]
    check(second.resolve().parent == folder.parent.resolve() and (second/"locked.json").exists(), "来源未锁定")
    other, grades = snapshot(second)
    check(fingerprint([{t["uid"]:[t,ratings[k]] for k,t in originals.items()},
                       {t["uid"]:[t,grades[k]] for k,t in other.items()}]) == data["sources"], "裁决来源变更")
    out = create(list(originals.values()),read(first/"private.json")["source"],"final")
    final = load(out)
    by_uid = {t["uid"]:ratings[k] for k,t in originals.items()}
    check(resolved.keys()<=by_uid.keys(), "裁决编号错配")
    for k,t in final.items():
        item, rating = resolved.get(t["uid"],(t,by_uid[t["uid"]]))
        check(item==t,"裁决题目错配")
        edit(out,final,k,dict(rating,revision=0))
    snapshot(out,lock=True)
    return out
