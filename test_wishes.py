"""离线自测：/愿望 的渲染截断与权限失败收口。

跑法：用装好 AstrBot 的解释器执行本文件，不需要启动机器人。
    python -X utf8 test_wishes.py
"""
import importlib.util
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _stub_astrbot():
    """把 astrbot 的几个 import 换成空壳，只为把 main.py 导进来。"""
    def mod(name, **attrs):
        m = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(m, k, v)
        sys.modules[name] = m
        return m

    class _Star:
        def __init__(self, *a, **kw):
            pass

    class _Filter:
        def llm_tool(self, **kw):
            return lambda fn: fn

        def command(self, *a, **kw):
            return lambda fn: fn

    class _Cmd:
        def __init__(self, *a, **kw):
            pass

    mod("astrbot", logger=types.SimpleNamespace(warning=lambda *a, **k: None,
                                                info=lambda *a, **k: None,
                                                error=lambda *a, **k: None))
    mod("astrbot.api")
    mod("astrbot.api.event", AstrMessageEvent=object, filter=_Filter())
    mod("astrbot.api.message_components", Plain=object)
    mod("astrbot.api.star", Context=object, Star=_Star,
        StarTools=types.SimpleNamespace(get_data_dir=lambda n: Path(".")))
    mod("astrbot.core")
    mod("astrbot.core.config")
    mod("astrbot.core.config.astrbot_config", AstrBotConfig=dict)
    mod("astrbot.core.message")
    mod("astrbot.core.message.message_event_result", MessageChain=object)


def load_module():
    _stub_astrbot()
    spec = importlib.util.spec_from_file_location("wish_main", HERE / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    m = load_module()
    ok = 0
    total = 0

    def check(name, cond, extra=""):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
            print(f"  ok   {name}")
        else:
            print(f"  FAIL {name} {extra}")

    items = [
        {"date": "2026-11-23", "time": "21:00", "tool": "查快递", "why": "主人常问快递到哪了"},
        {"date": "2026-11-23", "time": "21:05", "tool": "查天气", "why": "x" * 100},
        {"date": "2026-11-23", "time": "21:06", "tool": "", "why": ""},
    ]
    out = m.render_wishes(items, limit=10, why_show=40)
    check("表头含条数上限", "最多 10 条" in out)
    check("三条都在", out.count("[2026-11-23") == 3, out)
    check("新→旧顺序", out.index("查天气") < out.index("查快递"))
    check("原因截断到 40 字", ("（" + "x" * 40 + "）") in out)
    check("空原因兜底", "没写原因" in out)
    check("空工具名兜底", "（没说名字）" in out)
    check("换行被压平", "\n" not in out.split("\n")[1])

    many = [{"date": "d", "time": "t", "tool": f"w{i}", "why": ""} for i in range(20)]
    out2 = m.render_wishes(many, limit=10, why_show=40)
    check("超过上限只留最后 10 条", out2.count("[d t]") == 10 and "w19" in out2 and "w9" not in out2)

    long_why = [{"date": "d", "time": "t", "tool": "a", "why": "多行\n原因\n混进来"}]
    out3 = m.render_wishes(long_why)
    check("多行原因被压成一行", "多行 原因 混进来" in out3, out3)

    check("常量存在", m.SHOW_LIMIT == 10 and m.WHY_SHOW == 40)

    print(f"\n{ok}/{total} passed")
    return 0 if ok == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
