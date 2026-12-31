"""只用合成记录，不需要原片、模型或真实盲评文件。"""
import csv
from collections import Counter
from http.client import HTTPConnection
import json
from threading import Thread

import pytest

from src.eval.family.review import audit, design, packs, scoring as s, server, times
from src.eval.family.corpus import read, save
from src.eval.family.ablation import fingerprint


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "WORK", tmp_path)


@pytest.mark.parametrize("text,kind,start", [
    ("等了10秒", "持续时间", 10), ("-5秒", "非法", None), ("01:30秒", "时间点", 90),
    ("在1分30秒", "时间点", 90), ("01:65", "非法", None), ("约 1.5 秒", "时间点", 1.5),
    ("不是在第15秒", "否定", 15), ("进度：12秒", "播放进度", 12),
    ("10秒", "不确定", 10), ("原片：2 秒", "时间点", 2), ("3-2秒", "非法", None),
    ("2.5至3.9秒", "区间", 2.5), ("播放到01:30", "播放进度", 90),
])
def test_time(text, kind, start):
    row, = times.extract(text, 90)
    assert row["kind"] == kind and row.get("start") == start
    if kind == "时间点":
        assert row["end"] is None


def test_boundaries():
    x,y,z,w = times.extract("第2秒，第2秒，2-5秒，第5.01秒", 5, [(2.01,4),(4,5)])
    assert x["offset"] != y["offset"] and not x["contained"]
    assert z["visible"] and not z["contained"] and not w["visible"]


def item(n=1, failed=False, kind="quality"):
    uid = "PRIVATE"+str(n)
    return dict(uid=uid, qid=str(n), kind=kind, video="secret", limit=12, question="合成题",
                points="要点", answer="[调用失败]" if failed and kind=="quality" else "合成文本",
                finish="length" if failed else "stop", contested=failed,
                meta=dict(failed=failed, fixed=dict(code=uid), video="secret", time_s=12,
                          answerable=True, method="A", qid=str(n)))


def grade(value="2"):
    claim = dict(claim="合成", original="第2秒", reason="核验", cited="1", exists="1",
                 locatable="1", entails="1", spans=[[1,3]])
    return dict(status="已完成", revision=0, grade=value, supported="1", spoiler="0",
                refused="0", refusal_valid="0", fabrication="0", reason="合成", claims=[claim])


def complete(folder, value="2"):
    tasks = packs.load(folder)
    for k,t in tasks.items():
        entry = dict(status="已完成", revision=0) if t["meta"]["failed"] else grade(value)
        s.edit(folder,tasks,k,entry)
    s.snapshot(folder,lock=True)
    return folder


def test_strict():
    f = complete(packs.create([item(),item(2,True)], "test"))
    out = s.export(f)
    assert read(out/"strict.json")["methods"]["A"]["failure"]["value"] == .5
    report = read(out/"statistics.json")
    assert report["A/original/all"]["spoiler"]["missing"] == 1
    assert report["A/original/all"]["full"]["n"] == 2
    assert report["A/original/common"]["total"] == report["A/exclude/all"]["total"] == 1
    with pytest.raises(ValueError):
        s.edit(f,packs.load(f),next(iter(packs.load(f))),grade())


def test_multispan():
    f = packs.create([item()], "test")
    tasks = packs.load(f)
    d = grade()
    d["claims"].append(grade()["claims"][0])
    d["claims"][1]["spans"].append([5,7])
    s.edit(f,tasks,next(iter(tasks)),d)
    s.snapshot(f,lock=True)
    out = s.export(f)
    assert not (out/"quality.csv").exists()
    assert read(out/"compatibility.json")["multi"]
    assert read(out/"statistics.json")["all/original/all"]["claims_entails"]["count"] == 2
    d["claims"][1]["spans"][1][1] = 13
    with pytest.raises(ValueError):
        s.validate(item(),d)


def test_conflict_and_missing():
    f = packs.create([item()], "test")
    tasks = packs.load(f)
    k = next(iter(tasks))
    for d in (dict(grade(),fabrication="1"),dict(grade(),claims=[]),dict(grade(), grade="3")):
        with pytest.raises(ValueError):
            s.edit(f,tasks,k,d)
    s.edit(f,tasks,k,dict(status="未完成",revision=0,reason="草稿"))
    assert s.draft(f,k)["reason"] == "草稿"
    with pytest.raises(ValueError):
        s.edit(f,tasks,k,grade())
    with pytest.raises(ValueError):
        s.snapshot(f,lock=True)
    data = read(f/"private.json")
    data["tasks"][k]["meta"]["method"] = "C"
    save(f/"private.json",data)
    with pytest.raises(ValueError):
        packs.load(f)


def test_agreement_merge():
    a,b = [complete(packs.create([item(),item(2)],"test"),v) for v in ("2","1")]
    out = s.compare(a,b,True)
    assert len(read(out/"disputes.json")) == 2
    resolution = out.parent/read(out/"resolution.json")["folder"]
    final = s.merge(complete(resolution))
    assert all(d["grade"]=="2" for d in s.snapshot(final)[1].values())
    assert s.agreement([("0","0"),("1","1"),(None,"0")])["kappa"] == 1
    assert s.agreement([("0","0"),("1","2"),("2","2")],True)["kappa"] == pytest.approx(2/3)
    assert s.agreement([("0","1")]*3)["kappa"] is None
    assert s.agreement([])["reason"]


def test_diagnostic():
    t = item(2,True,"diagnostic")
    d = dict(status="已完成", reason="合成", revision=0, **dict.fromkeys(packs.DIAG,"0"),
             points=[dict(text="甲", supported="1"), dict(text="乙", supported="0")])
    s.validate(t,d)
    assert s.report([(t,d)])["A/original/length"]["coverage"]["value"] == .5
    f = packs.create([t],"test")
    tasks = packs.load(f)
    s.edit(f,tasks,next(iter(tasks)),d)
    out = s.export(f)
    assert (out/"truncation_diagnostics.csv").exists() and not (out/"strict.json").exists()
    with pytest.raises(ValueError):
        s.validate(t,dict(d,points=[]))


def test_loopback():
    a,b = [packs.create([item()],"test") for _ in range(2)]
    with server.server(a,0,"synthetic") as http:
        worker = Thread(target=http.serve_forever,daemon=True)
        worker.start()
        def post(route, data, session=""):
            conn = HTTPConnection("127.0.0.1",http.server_port,timeout=5)
            conn.request("POST","/"+route,json.dumps(data),{"Content-Type":"application/json","X-Session":session})
            response = conn.getresponse()
            result = response.status, json.load(response)
            conn.close()
            return result
        try:
            assert post("queue",{})[0] == 403
            token = post("unlock",dict(password="synthetic"))[1]["session"]
            code = post("queue",{},token)[1]["tasks"][0]["id"]
            body = post("task",dict(id=code),token)[1]
            assert not any(k in json.dumps(body) for k in ("secret","PRIVATE","meta","method","uid","qid"))
            assert post("task",dict(id=next(iter(packs.load(b)))),token)[0]==404
            assert post("private.json",dict(id=code),token)[0]==404
            assert post("clip",dict(id=code,start=12),token)[0]==400
        finally:
            http.shutdown()
            worker.join()


def test_plan(monkeypatch):
    qs = [dict(qid=str(i), video_id="v", time_s=5) for i in range(20)]
    idx, payloads = [], {}
    for q in qs:
        row = q.copy()
        for g in "ABC":
            pid = g+q["qid"]
            payloads[pid] = dict(system="固定",user=pid)
            row[g] = dict(payload_id=pid,input_sha256=fingerprint(payloads[pid]))
        idx.append(row)
    monkeypatch.setattr(design.pilot.blind_v2,"frozen_inputs",lambda **kw:(qs,idx,payloads))
    dry = design.prepare()
    f = design.prepare(mock=True,stop=37)
    assert f != dry and len(read(f/"mock.json")["rows"]) == 37
    design.prepare(mock=True,resume=f)
    plan = read(f/"plan.json")
    assert len(read(f/"mock.json")["rows"]) == len(plan) == 720
    assert len(set(x["binding"] for x in plan)) == 720
    assert set(Counter((x["repeat"],x["condition"],x["slot"]) for x in plan).values()) == {15}
    for p in plan:
        assert p["messages"]["user"] == p["source"]["payload_id"]
        assert p["params"]["max_tokens"] == (320 if p["condition"] in ("G0","G2") else 640)
        assert (p["messages"]["system"] == "固定") == (p["condition"] in ("G0","G1"))
    with pytest.raises(ValueError):
        design.prepare(mock=True,resume=dry)
    plan[0]["repeat"] = 99
    save(f/"plan.json",plan)
    with pytest.raises(ValueError):
        design.prepare(mock=True,resume=f)


def test_template():
    with (packs.template()/"questions.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert Counter(r["category"] for r in rows) == packs.QUOTA
    assert len({r["slot"] for r in rows}) == 10
    assert not any(r["question"] for r in rows)
    with pytest.raises(ValueError):
        s.validate(dict(kind="author",question="事实",limit=3),
                   dict(status="已完成",question="合成",version="v1",reason="合成",points=[]))


def test_receipt():
    spec = dict(input_sha256=fingerprint({}),payload_id="x",method="A",qid="q",
                manifest_sha256="m",condition="natural")
    a = dict(spec,status="ok",answer="合成")
    a["answer_sha256"] = audit.p.blind_v2.answer_digest(a)
    x = dict(number=1,response_id="r",model_returned=audit.p.MODEL,status="ok",finish_reason="stop",
             input_tokens=2,output_tokens=2,estimated_cny=.000020,latency_s=1,answer="合成")
    record = dict(final=a,attempts=[x])
    assert audit.inspect_record(spec,record,{}) == x
    x["estimated_cny"] = 0
    with pytest.raises(ValueError):
        audit.inspect_record(spec,record,{})


def test_label_and_point_lock():
    t = dict(kind="label",limit=3)
    decision = dict(status="已完成",spans=[[0,2]],reason="合成",**dict.fromkeys(packs.LABEL,"示例"))
    s.validate(t,decision)
    with pytest.raises(ValueError):
        s.validate(t,dict(decision,spans=[[1,4]]))
    a,b = item(1,False,"diagnostic"),item(2,False,"diagnostic")
    b["qid"] = b["meta"]["qid"] = a["qid"]
    f = packs.create([a,b],"test")
    tasks = packs.load(f)
    for k in tasks:
        s.edit(f,tasks,k,dict(status="已完成",revision=0,reason="测试",**dict.fromkeys(packs.DIAG,"1"),
                              points=[dict(text=k,supported="0")]))
    with pytest.raises(ValueError):
        s.snapshot(f,lock=True)


def test_distributed():
    tasks = packs.distribute([dict(qid=i) for i in range(20) for _ in range(3)])
    seq = [t["qid"] for t in tasks.values()]
    assert len(set(seq[:20]))==20 and seq[:20]==seq[20:40]==seq[40:]


def test_failed_dispute():
    failed = item(1,True)
    s.validate(failed,dict(status="已完成"))
    with pytest.raises(ValueError):
        s.validate(failed,grade())
    f = packs.create([failed],"test")
    tasks = packs.load(f)
    s.edit(f,tasks,next(iter(tasks)),dict(status="待裁决",reason="争议",revision=0))
    with pytest.raises(ValueError):
        s.snapshot(f,lock=True)


def test_blank_diagnostic(tmp_path,monkeypatch):
    f = audit.fresh("test")
    (f/"blind").mkdir()
    monkeypatch.setattr(packs,"VIDEOS",f)
    monkeypatch.setattr(packs.old,"RUN",f)
    monkeypatch.setattr(packs,"audit",lambda:f)
    (f/"secret.mp4").touch()
    t = item(1,True,"diagnostic")
    save(f/"audit.json",dict(legacy=f.name,source="test"))
    save(f/"blind/private_key.json",{t["uid"]:dict(t["meta"],payload_id="p")})
    save(f/"cases.json",[dict(qid=t["qid"],video_id="secret",question="题目",history="",points="要点",
                              forbidden="",time_s=12,groups={"A":dict(payload_id="p",answer="合成",finish="length")})])
    out = packs.make("diagnostic")
    assert (out/"point_rubric.csv").exists()
    with (out/"truncation_diagnostics.csv").open(encoding="utf-8-sig") as stream:
        row, = csv.DictReader(stream)
    assert row["original_answer"]=="合成" and row["core_answer_present"]==row["required_points_supported"]==""
    pair = dict(kind="pair",answer="甲",other="乙")
    assert packs.public_task(pair,True)["answer"]!=packs.public_task(pair,False)["answer"]
