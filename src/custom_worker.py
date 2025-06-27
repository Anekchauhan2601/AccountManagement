from uvicorn_worker import UvicornWorker

from config import settings


class CustomWorker(UvicornWorker):
    CONFIG_KWARGS = {
        "loop": "uvloop",
        "http": "httptools",
        "reload": settings.reload,
        "log_level": settings.log_level,
        "use_colors": True,
        "root_path": settings.APP_PREFIX,
        "reload_dirs": ["src"],
        "lifespan": "on",
    }
