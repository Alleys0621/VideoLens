"""独立管理命令。真实回答没有生成入口。"""
import argparse

from src.core.logging import get_logger
from . import design, packs, scoring, server
from .audit import audit, check
from ..corpus import WORK, read

logger = get_logger(__name__)


def folder(name):
    root = (WORK/"runs").resolve()
    path = (root/name).resolve()
    check(path.parent == root and path.is_dir(), "请选择已有的独立目录")
    return path


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("audit")
    subs.add_parser("template")
    author = subs.add_parser("author")
    author.add_argument("video")
    author.add_argument("time", type=float)
    author.add_argument("category", choices=packs.QUOTA)
    make = subs.add_parser("make")
    make.add_argument("kind", choices=("quality","diagnostic","label","pair"))
    for action in ("serve","lock","export","repeat","compare","merge"):
        command = subs.add_parser(action)
        command.add_argument("folder",type=folder)
        if action=="serve":
            command.add_argument("--port", type=int, default=8765)
        if action=="compare":
            command.add_argument("second",type=folder)
            command.add_argument("--repeat",action="store_true")
    plan = subs.add_parser("plan")
    plan.add_argument("--mock",action="store_true")
    plan.add_argument("--resume",type=folder)
    plan.add_argument("--stop",type=int)
    plan.add_argument("--repeats",type=int,default=3)
    args = parser.parse_args()
    op = args.action
    if op=="audit":
        out = audit()
    elif op=="template":
        out = packs.template()
    elif op=="author":
        out = packs.independent(args.video,args.time,args.category)
    elif op=="plan":
        out = design.prepare(args.repeats,args.mock,args.resume,args.stop)
    elif op=="make":
        out = packs.make(args.kind)
    elif op=="serve":
        return server.serve(args.folder,args.port)
    elif op=="lock":
        scoring.snapshot(args.folder,lock=True)
        out = args.folder
    elif op=="repeat":
        tasks = packs.load(args.folder)
        check((args.folder/"locked.json").exists(), "请先锁定原副本")
        out = packs.create(list(tasks.values()),read(args.folder/"private.json")["source"],"repeat")
    elif op=="compare":
        out = scoring.compare(args.folder,args.second,args.repeat)
    elif op=="merge":
        out = scoring.merge(args.folder)
    else:
        out = scoring.export(args.folder)
    logger.info("操作完成 %s",out)


if __name__=="__main__":
    main()
