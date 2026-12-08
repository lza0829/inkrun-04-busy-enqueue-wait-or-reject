#!/usr/bin/env python3
"""根入口：twin_busy_in_during_hold.py

任务书以裸名点名该双线程夹具；实现与全部断言在
``fixtures/twin_busy_in_during_hold.py``，本文件只做转发，保证
`python twin_busy_in_during_hold.py` 与
`python fixtures/twin_busy_in_during_hold.py` 等价。
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parent / "fixtures" / "twin_busy_in_during_hold.py"

if __name__ == "__main__":
    sys.argv[0] = str(TARGET)
    runpy.run_path(str(TARGET), run_name="__main__")
