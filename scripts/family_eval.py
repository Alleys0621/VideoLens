"""离线实验命令行。使用 python -m scripts.family_eval --help 查看参数。"""
import argparse
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

from src.eval.family.corpus import (ROOT, WORK, LEGACY, S2, align_legacy, csv_out, digest,
                                    load_episodes, probes, read, save)
from src.eval.family.labels import make_pack, manual_diagnostics, manual_metrics, parse_labels, write_page
from src.eval.family.report import report
from src.eval.family.retrieval import DEPTH, MODEL, evaluate, retrieval


def provenance():
    paths = [Path(__file__).resolve(), ROOT / "src/agent/retriever.py",
             ROOT / "src/agent/playback.py", ROOT / "src/agent/companion.py",
             ROOT / "src/agent/hierarchy.py", ROOT / "src/agent/video_utils.py",
             *sorted((ROOT / "src/eval/family").glob("*.py"))]
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    return dict(commit=commit, python=sys.version, platform=platform.platform(),
                source_sha256={p.relative_to(ROOT).as_posix(): digest(p) for p in paths})


def main():
    parser = argparse.ArgumentParser(description="《家有儿女》评测与原片标注")
    parser.add_argument("cmd", choices=["run", "prepare", "check", "score"])
    parser.add_argument("--labels", type=Path, help="标注台导出的 JSON。run 不传则用自动台词探针")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--temporal", action="store_true", help="按同一事件对比刚才追问与集末回溯")
    group.add_argument("--causal", action="store_true", help="四集多事件因果证据链开发题")
    group.add_argument("--pair-preview", action="store_true", help="本地 BGE 生成 P1 与 H3 配对输入，不生成回答")
    parser.add_argument("--bm25-only", action="store_true", help="不依赖本地 BGE 模型，只跑 BM25")
    parser.add_argument("--model", default=MODEL, help="本机已有 BGE 权重名或快照目录")
    parser.add_argument("--generate", action="store_true", help="仅限人工题。显式调用项目云端文本模型，产生费用")
    parser.add_argument("--grades", type=Path, help="填完的盲评 CSV，与运行目录中的 answer_key.json 配套")
    args = parser.parse_args()
    if args.pair_preview and (args.cmd != "run" or not args.labels or args.generate
                              or args.bm25_only or not args.model.strip()):
        parser.error("--pair-preview 仅支持 run --labels，不能与 --generate 或 --bm25-only 同用")
    if (args.temporal or args.causal) and (args.cmd != "run" or args.labels or args.bm25_only):
        parser.error("--temporal 和 --causal 仅支持带向量的独立 run")
    if args.cmd == "score":
        if not args.grades:
            parser.error("score 需要 --grades")
        from src.eval.family.answers import score
        print(score(args.grades))
        return
    if args.cmd == "check" and not args.labels:
        parser.error("check 需要 --labels")
    if args.generate and (not args.labels or args.bm25_only or args.cmd != "run"):
        parser.error("--generate 需要 run --labels 和本地向量模型")
    start = perf_counter()
    eps = load_episodes()
    pack = make_pack(eps)
    WORK.mkdir(parents=True, exist_ok=True)
    if args.cmd == "prepare":
        write_page(pack)
        print(WORK / "标注台.html")
        return
    manual = None
    example = False
    if args.causal:
        from src.eval.family.causal import causal_questions
        questions = causal_questions(eps)
    elif args.temporal:
        from src.eval.family.compare import temporal_questions
        questions = temporal_questions(eps)
    elif args.labels:
        example = read(args.labels).get("source") == "assistant_demo"
        questions, audio, events = parse_labels(pack, args.labels)
        manual = manual_metrics(eps, audio, events)
        print(f"完成标注　问答 {len(questions)}，语音 {len(audio)}，事件 {len(events)}")
        if args.cmd == "check":
            print(manual)
            return
    else:
        questions = [q for ep in eps.values() for q in probes(ep)]
    model = None if args.bm25_only else args.model
    suffix = "_temporal" if args.temporal else ("_demo" if example else ("_manual" if args.labels else "_probe"))
    if args.causal:
        suffix = "_causal"
    if args.pair_preview:
        suffix = "_pair_preview"
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f") + suffix
    folder = WORK / "runs" / run_id
    folder.mkdir(parents=True)
    manifest = dict(run_id=run_id, version=pack["version"], model=model, depth=DEPTH, online_depth=5,
                    label_sha256=digest(args.labels) if args.labels else None,
                    inputs={key: ep.files for key, ep in eps.items()}, generated=args.generate,
                    libraries={k: version(k) for k in (["numpy", "jieba"] +
                               (["torch", "transformers"] if model and questions else []))}, **provenance())
    if args.pair_preview:
        from src.eval.family.pair_preview import run_preview
        extra = ["src/agent/episode_snapshot.py", "tests/test_pair_preview.py",
                 "tests/test_family_eval.py", "tests/test_retrieval_cache.py"]
        manifest["source_sha256"].update({f: digest(ROOT / f) for f in extra if (ROOT / f).is_file()})
        manifest["command"] = ["python", "-m", "scripts.family_eval", *sys.argv[1:]]
        print(f"受控离线预览目录 {folder}", flush=True)
        run_preview(folder, eps, questions, manifest)
        manifest["offline_seconds"] = round(perf_counter() - start, 3)
        save(folder / "manifest.json", manifest)
        return
    legacy = []
    if LEGACY.exists() and S2 in eps:
        manifest["legacy_sha256"] = digest(LEGACY)
        legacy = align_legacy(read(LEGACY)["segments"], list(eps[S2].segs.values()))
    if manual is not None:
        save(folder / "labels.json", read(args.labels))
    save(folder / "questions.json", questions)
    print(f"运行目录 {folder}，题数 {len(questions)}", flush=True)
    predictions, revision = retrieval(eps, questions, model)
    save(folder / "predictions.json", predictions)
    summary, details = evaluate(eps, questions, predictions)
    if manual is not None:
        diagnostic, locations = manual_diagnostics(eps, questions, predictions)
        manual.update(diagnostic)
        save(folder / "manual.json", manual)
        if locations:
            csv_out(folder / "location.csv", locations)
    report(folder, eps, legacy, questions, predictions, summary, details, manual, model, example)
    manifest.update(model_revision=revision, offline_seconds=round(perf_counter()-start, 3))
    save(folder / "manifest.json", manifest)
    if args.generate and questions:
        from src.eval.family.answers import generate
        generate(folder, eps, questions, predictions, model)
    print(folder / "报告.md")


if __name__ == "__main__":
    main()
