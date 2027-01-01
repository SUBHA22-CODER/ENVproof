import os
import subprocess

import requests
import urllib3
import yaml

TOKEN_NAME = "SERVICE_TOKEN"


def settings(text):
    return yaml.safe_load(text)


def token():
    return os.environ["SERVICE_TOKEN"]


def session():
    return requests.Session(), urllib3.__version__


def revision():
    try:
        return subprocess.run(["git", "--version"], capture_output=True, text=True).stdout
    except FileNotFoundError:
        return "unknown"


DATA = "/Users/priya/projects/service/data.csv"
