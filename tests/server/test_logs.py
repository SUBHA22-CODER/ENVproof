from __future__ import annotations

import json
import logging
import logging.config

from envproof.server.logs import JsonFormatter, config


def test_one_line_of_json_even_for_hostile_text():
    record = logging.LogRecord("x", logging.WARNING, "f", 1, "git said %s", ('a\n{"level": "INFO"}',), None)
    line = JsonFormatter().format(record)
    assert "\n" not in line
    assert json.loads(line)["message"] == 'git said a\n{"level": "INFO"}'
    assert json.loads(line)["level"] == "WARNING"


def test_configuration_is_valid():
    root, level = logging.getLogger(), logging.getLogger().level
    handlers = root.handlers[:]
    try:
        logging.config.dictConfig(config("info"))
        assert root.level == logging.INFO
    finally:
        root.handlers[:], root.level = handlers, level
