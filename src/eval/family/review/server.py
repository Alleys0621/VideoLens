"""仅在回环地址提供单个评委副本，管理员文件不在路由中。"""
import getpass
import json
import math
import secrets
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

from src.core.logging import get_logger
from .packs import VIDEOS, public_task, load
from ..corpus import read
from .scoring import draft, edit

logger = get_logger(__name__)


def clip(item, start):
    if not math.isfinite(start) or not 0 <= start < item["limit"]:
        raise ValueError("片段起点超出播放进度")
    duration = min(32, item["limit"]-start)
    path = (VIDEOS/(item["video"]+".mp4")).resolve()
    if not path.is_relative_to(VIDEOS.resolve()) or not path.is_file():
        raise ValueError("本地原片不可用")
    cmd = ["ffmpeg","-v","error","-nostdin","-threads","2","-ss",str(start),"-i",str(path),
           "-t",str(duration),"-map","0:v:0","-map","0:a:0?","-map_metadata","-1","-map_chapters","-1",
           "-vf","scale=-2:360","-c:v","libx264","-preset","ultrafast","-threads","2","-c:a","aac",
           "-movflags","frag_keyframe+empty_moov+default_base_moof","-f","mp4","pipe:1"]
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60, check=True).stdout


def server(folder, port, password):
    tasks = load(folder)
    order = read(folder/"order.json") if next(iter(tasks.values()))["kind"]=="pair" else {}
    mutex, media = Lock(), Lock()
    session = secrets.token_urlsafe(32)
    page = Path(__file__).with_name("desk.html").read_bytes()

    class Desk(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data, mime="application/json", status=200):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; media-src blob:; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def valid(self):
            host = "127.0.0.1:"+str(self.server.server_port)
            return self.headers.get("Host")==host and self.headers.get("Origin","http://"+host)=="http://"+host

        def do_GET(self):
            if self.path=="/" and self.valid():
                return self.reply(page, "text/html; charset=utf-8")
            self.reply({},status=404)

        def do_POST(self):
            if not self.valid() or self.headers.get("Content-Type")!="application/json":
                return self.reply({},status=403)
            try:
                size = int(self.headers.get("Content-Length","0"))
                if not 0 < size <= 150000:
                    raise ValueError("请求大小无效")
                data = json.loads(self.rfile.read(size))
                if self.path=="/unlock" and secrets.compare_digest(str(data.get("password","")).encode(),
                                                                    password.encode()):
                    return self.reply(dict(session=session))
                if not secrets.compare_digest(self.headers.get("X-Session",""),session):
                    return self.reply({},status=403)
                if self.path=="/queue":
                    return self.reply(dict(locked=(folder/"locked.json").exists(),
                                           tasks=[dict(id=k,status=draft(folder,k)["status"],
                                                       truncated=t["kind"]=="diagnostic" and t["finish"]=="length")
                                                  for k,t in tasks.items()]))
                code = data.get("id")
                if code not in tasks:
                    return self.reply({},status=404)
                task = tasks[code]
                if self.path=="/task":
                    return self.reply(dict(item=public_task(task, order.get(code,False)), draft=draft(folder,code)))
                if self.path=="/save":
                    with mutex:
                        return self.reply(edit(folder,tasks,code,data["draft"]))
                if self.path=="/clip":
                    with media:
                        return self.reply(clip(task,float(data["start"])), "video/mp4")
                self.reply({},status=404)
            except (TypeError,ValueError,KeyError,AttributeError,IndexError,OverflowError,subprocess.SubprocessError) as exc:
                safe = str(exc) if type(exc) is ValueError and str(exc).startswith(
                    ("请","有","未","评分","定位","质量","结论","失败","记录","版本","必答","裁决","不可","片段")) else "请检查评分、区间或视频条件"
                self.reply(dict(error=safe),status=400)
    return ThreadingHTTPServer(("127.0.0.1",port),Desk)


def serve(folder,port):
    password = getpass.getpass("本次评委访问口令（至少 10 字符，不回显）：")
    if len(password.strip()) < 10:
        raise ValueError("口令过短")
    with server(folder,port,password) as http:
        logger.info("评委工作台 http://127.0.0.1:%d/ ，按 Ctrl+C 停止",port)
        http.serve_forever()
