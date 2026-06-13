from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
import uvicorn, mimetypes
ROOT = Path(r"D:\xiangmu\2026\中国软件杯\EduForge408")
WEB = ROOT / "web"
app = FastAPI()
def resp(p):
    mt = mimetypes.guess_type(str(p))[0]
    if p.suffix == ".js": mt = "text/javascript"
    return FileResponse(p, media_type=mt)
@app.get("/")
def root(): return resp(WEB / "index.html")
@app.get("/{path:path}")
def file(path: str):
    p = (WEB / path).resolve()
    if WEB.resolve() in p.parents and p.exists() and p.is_file(): return resp(p)
    return resp(WEB / "index.html")
uvicorn.run(app, host="127.0.0.1", port=8877, log_level="warning")
