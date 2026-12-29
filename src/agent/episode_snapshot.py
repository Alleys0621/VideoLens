"""按内容版本读取同一剧集的知识、画面和音频。"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from src.core.helpers.json_utils import load_json
from src.core.logging import get_logger

logger = get_logger(__name__)


class _Changed(RuntimeError):
    pass


def _version(paths):
    return tuple(sha256(p.read_bytes()).digest() if p.is_file() else None for p in paths)


@lru_cache(maxsize=8)
def _load(paths, version):
    if version[0] is None:
        raise FileNotFoundError("缺少 stage3_kb.json，请先建库")
    kb, visual, audio = [load_json(str(p)) if digest is not None else {}
                         for p, digest in zip(paths, version, strict=True)]
    # 读完再核对，变化中的内容不能写入旧版本的 LRU。
    if _version(paths) != version:
        raise _Changed
    return (kb.get("events") or [], kb.get("actions") or [], visual.get("scenes") or [],
            audio.get("segments") or [],
            [a.get("related_event_ids") or [] for a in kb.get("arc_updates") or []])


def read_episode(directory: Path):
    """在稳定读取窗口内取得只读快照，最多尝试三次。"""
    paths = tuple(directory / name for name in ("stage3_kb.json", "visual.json", "audio.json"))
    for _ in range(3):
        try:
            version = _version(paths)
            # 命中内存时也排除跨文件读取过程中发生的换版。
            if version != _version(paths):
                raise _Changed
            return _load(paths, version)
        except (_Changed, FileNotFoundError, ValueError) as exc:
            logger.warning("剧集读取不稳定，重试（%s）", type(exc).__name__)
            error = exc
    if isinstance(error, FileNotFoundError):
        raise error
    raise RuntimeError("无法取得稳定的剧集数据，已尝试三次") from error


read_episode.cache_clear = _load.cache_clear
read_episode.cache_info = _load.cache_info
