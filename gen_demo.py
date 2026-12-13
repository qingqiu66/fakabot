"""生成管理后台静态快照（旧命令名，等价于 snapshot_ui.py）。

    python gen_demo.py
    → _ui_snapshot/*.html（可直接双击打开，也能拿去跑 ui-interaction-spec 门禁）
"""
import asyncio

from snapshot_ui import render


if __name__ == "__main__":
    asyncio.run(render())
