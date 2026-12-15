#!/usr/bin/env python3
"""CLI entry point for the OptMATH-interface FJSP CP-SAT generator.

修改下面两个默认配置即可：
- EXPECTED_INSTANCES_PER_LANGUAGE：每个语言生成的实例数（中英文各一份）；
- APPEND：True=追加到已有数据，False=覆盖已有数据。

每次运行会自动生成随机种子；实际种子会打印在 Configuration 行并写入 metadata。
如需复现某次结果，可在命令行用 --seed 指定该种子。
命令行 --num / --seed / --write-mode 仍可覆盖这里的默认配置。
"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from optmath_cpsat.pipeline import main


# ==================== 默认配置 ====================
# 每个语言生成多少个实例（英文和中文各 --num 个，总记录数约为 2 * --num）
EXPECTED_INSTANCES_PER_LANGUAGE = 100
# True = 追加到已有数据；False = 覆盖已有数据
APPEND = False
# 每次运行自动生成随机种子，避免忘记设置种子
RANDOM_SEED = secrets.randbelow(2**31 - 1) + 1
# ==================================================


if __name__ == "__main__":
    raise SystemExit(
        main(
            default_num=EXPECTED_INSTANCES_PER_LANGUAGE,
            default_seed=RANDOM_SEED,
            default_write_mode="append" if APPEND else "overwrite",
        )
    )
