"""离线分发评委副本。浏览器只接收 public_task 的白名单字段。"""
import re
import secrets
import subprocess
from pathlib import Path

from .. import blind_v2 as v, pilot, pilot_analysis as old
from ..corpus import ROOT, csv_out, read, save
from ..ablation import fingerprint
from .audit import audit, fresh, check

RNG = secrets.SystemRandom()
DIAG = ("core_answer_present", "sentence_complete", "citation_complete", "contradiction",
        "fabrication", "spoiler", "usable")
DISPUTES = {"103": "位置指场景还是时间", "106": "首条发言人与饭桌范围", "110": "核验聚餐是否已发生",
            "206": "未打折事实及人物归属", "207": "质疑的对象与含义", "209": "礼物能否指代红包",
            "210": "目标是否已经揭晓"}
LABEL = ("interpretations", "decision", "reviewer", "version")
QUOTA = {"事实": 30, "时序": 20, "因果": 20, "人物关系": 10, "不可答": 20}
VIDEOS = ROOT/"data/videos"


def public_task(item, swap=False):
    fields = ("question", "history", "points", "forbidden", "answer", "other", "issue", "kind", "ranges", "limit")
    task = {k: item[k] for k in fields if k in item}
    for k in ("answer", "other"):
        if k in task:
            task[k] = re.sub(r"家有儿女/第[一二]季/第\d+集_?", "", task[k])
    if swap and item["kind"] == "pair":
        task["answer"], task["other"] = task["other"], task["answer"]
    return task


def distribute(items):
    pools = {}
    for item in items:
        pools.setdefault(item["qid"], []).append(item)
    keys = list(pools)
    RNG.shuffle(keys)
    for pool in pools.values():
        RNG.shuffle(pool)
    ordered = []
    while any(pools.values()):
        for k in keys:
            if pools[k]:
                ordered.append(pools[k].pop())
    return {secrets.token_hex(6): v for v in ordered}


def create(items, source, kind="review"):
    out = fresh(kind)
    tasks = distribute(items)
    check(len(tasks) == len(items) > 0, "任务为空或编号重复")
    record = dict(source=source, tasks=tasks, binding=fingerprint([source,tasks]))
    if items[0]["kind"] == "pair":
        order = {code:bool(secrets.randbits(1)) for code in tasks}
        save(out/"order.json", order)
        record["binding"] = fingerprint([source,tasks,order])
    save(out/"private.json", record)
    (out/"drafts").mkdir()
    return out


def load(folder):
    data = read(folder/"private.json")
    tasks = data["tasks"]
    values = [data["source"],tasks]
    if tasks and next(iter(tasks.values()))["kind"]=="pair":
        order = read(folder/"order.json")
        check(order.keys()==tasks.keys(), "左右顺序缺失")
        values.append(order)
    check(data["binding"] == fingerprint(values), "任务绑定损坏")
    check(len({item["uid"] for item in tasks.values()}) == len(tasks) > 0, "编号重复或空副本")
    for item in tasks.values():
        if "meta" in item:
            m = item["meta"]
            check(item["uid"] == m["fixed"]["code"] and item["video"] == m["video"]
                  and item["limit"] == m["time_s"] and item["qid"] == m["qid"], "评分依据错配")
    check(all(re.fullmatch("[0-9a-f]{12}", key) for key in tasks), "编号非法")
    return tasks


def make(mode):
    base = audit()
    cases = read(base/"audit.json")
    key = read(old.RUN/"blind/private_key.json")
    by_pid = {v["payload_id"]: (code, v) for code, v in key.items()}
    items = []
    for case in read(base.parent/cases["legacy"]/"cases.json"):
        qid = case["qid"]
        video = case["video_id"]
        check((VIDEOS/(video+".mp4")).is_file(), "原片缺失")
        issue = DISPUTES.get(("1" if "/第一季/" in qid else "2")+qid[-2:])
        common = dict(qid=qid, question=case["question"], history=case["history"], points=case["points"],
                      forbidden=case["forbidden"], limit=case["time_s"], video=video, kind=mode,
                      contested=bool(issue))
        if mode == "label":
            if issue:
                items.append(dict(common, issue=issue, ranges=case["intervals"], uid=qid))
        elif mode == "pair":
            if case["pairs"]["AB"]["same_input"]:
                a, b = (case["groups"][g]["answer"] for g in "AB")
                items.append(dict(common, answer=a, other=b, uid=qid))
        else:
            for row in case["groups"].values():
                code, meta = by_pid[row["payload_id"]]
                text = meta["fixed"]["answer"] if mode == "quality" else row["answer"]
                items.append(dict(common, uid=code, meta=meta, answer=text, finish=row["finish"]))
    out = create(items, cases["source"], mode)
    if mode == "quality":
        for name in ("quality.csv", "citations.csv"):
            (out/name).write_bytes((old.RUN/"blind"/name).read_bytes())
    if mode == "diagnostic":
        csv_out(out/"point_rubric.csv", [dict(question=q["question"], reference=q["points"], point_id="",
                                              point_text="", version="") for q in items[::3]])
    if mode in ("diagnostic", "label"):
        export_extra(out, load(out), {})
    return out


def export_extra(out, tasks, drafts):
    rows = []
    kind = next(iter(tasks.values()))["kind"]
    order = read(out/"order.json") if kind=="pair" else {}
    for code, task in tasks.items():
        d = drafts.get(code, {})
        row = dict(anonymous_id=code, **public_task(task, order.get(code,False)))
        if kind == "diagnostic":
            pts = d.get("points", [])
            row.update(finish_reason=task["finish"], original_answer=task["answer"], **{k: d.get(k, "") for k in DIAG},
                       required_points_total=len(pts) if pts else "",
                       required_points_supported=sum(p["supported"]=="1" for p in pts)
                       if pts and d.get("status")=="已完成" else "",
                       point_details=pts)
        elif kind == "label":
            row.update(**{k: d.get(k, "") for k in LABEL}, original_version="EVAL-002B",
                       verification=d.get("spans", []))
        elif kind == "pair":
            row.update(same=d.get("same",""))
        elif kind == "author":
            row.update(category=task["question"], video_hash=task["uid"],
                       **{k:d.get(k,"") for k in ("question","history","points","forbidden","version")})
        row.update(reason=d.get("reason", ""), status=d.get("status", "未完成"))
        rows.append(row)
    name = {"diagnostic":"truncation_diagnostics", "label":"label_adjudication"}.get(kind, kind)
    csv_out(out/(name+".csv"), rows)


def template():
    out = fresh("independent")
    csv_out(out/"questions.csv", [dict(slot=slot, video="", prefix_s="", category=k, question="", history="",
                                       points="", intervals="", equivalent_groups="", forbidden="", version="")
                                   for slot in range(1,11) for k, n in QUOTA.items() for _ in range(n//10)])
    csv_out(out/"mapping_after_freeze.csv", [dict(slot="", question_id="", point_id="", equivalent_group="",
                                                 event_ids="", action_ids="", version="")])
    return out


def independent(video, limit, category):
    from ..corpus import load_episodes
    from hashlib import file_digest
    path = (VIDEOS/(video+".mp4")).resolve()
    check(path.is_relative_to(VIDEOS.resolve()) and category in QUOTA and video not in load_episodes(),
          "须使用独立视频及指定题型")
    def sha(p):
        with p.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest()
    identity = sha(path)
    check(all(identity != sha(VIDEOS/(k+".mp4")) for k in load_episodes()), "与开发视频重复")
    duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                              "-of", "csv=p=0", str(path)]))
    check(0 < limit <= duration, "前缀越界")
    return create([dict(video=video, qid=identity, uid=identity, kind="author", question=category,
                        limit=limit)], "independent-v1", "author")
