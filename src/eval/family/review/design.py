"""EVAL-003A 仅生成本地计划与模拟回执，无网络传输入口。"""
import random
from pathlib import Path

from .. import pilot
from ..ablation import fingerprint
from ..corpus import save, read
from .audit import fresh, check

SHORT = "优先直接给出结论，再列必要依据。尽量用一至三句话，复杂问题可适当增加。引用关键结论的原片秒数，区分事实和推断。缺证时说明缺失内容，不补写剧情，不重复问题。"
SEEDS = (20261230, 20261231, 20270101)


def design(qs, idx, payloads, repeats):
    check(1 <= repeats <= 3, "重复数须在 1 到 3 之间")
    plan = []
    for repeat, seed in enumerate(SEEDS[:repeats], 1):
        base = pilot.schedule(qs, idx, payloads, seed)
        rng = random.Random(seed)
        order = [0, 1, 3, 2]
        for j in range(0, len(base), 3):
            if j % 12 == 0:
                rng.shuffle(order)
            for slot in range(4):
                g = order[(slot+j//3) % 4]
                for spec in base[j:j+3]:
                    original = payloads[spec["payload_id"]]
                    message = dict(original)
                    if g >= 2:
                        message["system"] += "\n" + SHORT
                    params = dict(pilot.MODEL_PARAMS, max_tokens=640 if g%2 else 320, seed=seed)
                    record = dict(source=spec, repeat=repeat, condition=f"G{g}", slot=slot,
                                  format="short-v1" if g >= 2 else "original", model=pilot.MODEL,
                                  endpoint=pilot.ENDPOINT, params=params, messages=message,
                                  input_sha256=fingerprint(message), ordinal=len(plan)+1)
                    plan.append(dict(record, binding=fingerprint(record)))
    return plan


def prepare(repeats=3, mock=False, resume=None, stop=None):
    check(stop is None or mock and stop > 0, "中断点仅用于模拟且须为正数")
    plan = design(*pilot.blind_v2.frozen_inputs(**pilot.BINDING), repeats)
    expected = dict(protocol="003A-v1", mode="mock" if mock else "dry", repeats=repeats,
                    sha256=fingerprint(plan), n=len(plan),
                    scenario_cny=sum(1000*2 + 8*p["params"]["max_tokens"] for p in plan)/1e6,
                    model_calls=0)
    if resume:
        out = Path(resume)
        check(mock and read(out/"protocol.json") == expected and read(out/"plan.json") == plan,
              "实验绑定或模式不符")
    else:
        out = fresh("003a_mock" if mock else "003a_dry")
        save(out/"plan.json", plan)
        save(out/"protocol.json", expected)
    if mock:
        journal = out/"mock.json"
        if journal.exists():
            data = read(journal)
            check(data["plan"] == expected["sha256"] and data["rows"] ==
                  [receipt(p) for p in plan[:len(data["rows"])]], "模拟回执不一致")
            rows = data["rows"]
        else:
            rows = []
        for p in plan[len(rows):]:
            if stop is not None and len(rows) >= stop:
                break
            rows.append(receipt(p))
            if len(rows)%12 == 0 or len(rows) == stop or len(rows) == len(plan):
                pilot.atomic(journal, dict(plan=expected["sha256"], rows=rows))
    return out


def receipt(p):
    return dict(binding=p["binding"], status="模拟完成", answer=None, actual_cny=0)
