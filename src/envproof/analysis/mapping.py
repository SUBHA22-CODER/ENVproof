"""Import names that differ from package names, used only when installed metadata cannot answer."""

from __future__ import annotations

from packaging.utils import canonicalize_name

MODULE_TO_PACKAGE = {
    "attr": "attrs", "bs4": "beautifulsoup4", "cv2": "opencv-python", "Crypto": "pycryptodome", "dateutil": "python-dateutil",
    "discord": "discord.py", "docx": "python-docx", "dotenv": "python-dotenv", "fitz": "PyMuPDF", "flask_cors": "Flask-Cors",
    "flask_sqlalchemy": "Flask-SQLAlchemy", "git": "GitPython", "github": "PyGithub", "grpc": "grpcio",
    "jose": "python-jose", "jwt": "PyJWT", "kafka": "kafka-python", "ldap": "python-ldap", "magic": "python-magic",
    "mpl_toolkits": "matplotlib", "multipart": "python-multipart", "MySQLdb": "mysqlclient", "OpenSSL": "pyOpenSSL",
    "PIL": "Pillow", "pkg_resources": "setuptools", "playhouse": "peewee", "pptx": "python-pptx", "psycopg2": "psycopg2-binary",
    "pythoncom": "pywin32", "rest_framework": "djangorestframework", "serial": "pyserial", "skimage": "scikit-image",
    "sklearn": "scikit-learn", "slugify": "python-slugify", "socks": "PySocks", "telegram": "python-telegram-bot",
    "usb": "pyusb", "websocket": "websocket-client", "win32api": "pywin32", "win32con": "pywin32", "xdist": "pytest-xdist",
    "yaml": "PyYAML", "zmq": "pyzmq", "_pytest": "pytest", "jinja2": "Jinja2", "markdown": "Markdown", "MeCab": "mecab-python3",
    "nacl": "PyNaCl", "pylab": "matplotlib", "snowflake": "snowflake-connector-python", "speech_recognition": "SpeechRecognition",
    "tlz": "toolz", "twitter": "python-twitter", "igraph": "python-igraph", "faiss": "faiss-cpu", "levenshtein": "python-Levenshtein",
}  # fmt: skip


def guess_package(module: str) -> tuple[str, bool]:
    """Return a package name, and whether the name comes from the curated table rather than a guess."""
    top = module.split(".", maxsplit=1)[0]
    if top in MODULE_TO_PACKAGE:
        return MODULE_TO_PACKAGE[top], True
    return top.replace("_", "-") if "_" in top else top, False


def normalise(name: str) -> str:
    return str(canonicalize_name(name))


# Programs commonly missing from slim images, and the Debian package that provides each.
TOOL_TO_DEBIAN = {
    "gcc": "build-essential", "cc": "build-essential", "g++": "build-essential", "c++": "build-essential", "make": "build-essential",
    "git": "git", "curl": "curl", "wget": "wget", "ffmpeg": "ffmpeg", "ffprobe": "ffmpeg", "convert": "imagemagick",
    "magick": "imagemagick", "pdftotext": "poppler-utils", "pdftoppm": "poppler-utils", "tesseract": "tesseract-ocr",
    "pg_config": "libpq-dev", "psql": "postgresql-client", "mysql_config": "default-libmysqlclient-dev",
    "pkg-config": "pkg-config", "cmake": "cmake", "unzip": "unzip", "zip": "zip", "jq": "jq", "dot": "graphviz",
    "rsync": "rsync", "ssh": "openssh-client", "node": "nodejs", "npm": "npm", "sqlite3": "sqlite3", "java": "default-jre-headless",
    "pandoc": "pandoc", "xmllint": "libxml2-utils", "gs": "ghostscript", "ps": "procps", "python": "python3", "python3": "python3",
    "file": "file", "less": "less", "lsof": "lsof", "chromium": "chromium", "redis-server": "redis-server", "go": "golang-go",
    "openssl": "openssl", "swig": "swig", "ninja": "ninja-build", "patch": "patch",
}  # fmt: skip
