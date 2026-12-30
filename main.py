"""小鲸鱼的愿望清单：她想要新本事时，能自己记下来，还能戳一下主人。

为什么要有：她能用的工具是我们一个个加的。她想学新本事时，如果只在聊天里说一句，
话很快就被刷过去了——尤其是她在群里说、或者主人当时在忙的时候。
这个插件给她一个 `request_tool` 工具：
- 把「我想要什么、为什么、用起来大概什么样」写进一个清单文件（插件数据目录的 tool-wishes.jsonl）
- 顺手给主人发一条 QQ 提醒（可关）
- 同一天同一个名字只记一次，免得她反复念叨

她自己负责在聊天里跟主人提一句；这个清单负责「不丢」。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from astrbot import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Plain
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.config.astrbot_config import AstrBotConfig
from astrbot.core.message.message_event_result import MessageChain

NAME = "astrbot_plugin_dafeiyu_wish"

SHOW_LIMIT = 10       # /愿望 最多列几条
WHY_SHOW = 40         # 列表里每条原因最多显示多少字


class DafeiyuWish(Star):
    """愿望清单。"""

    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.conf = config
        self.path = Path(str(StarTools.get_data_dir(NAME))) / "tool-wishes.jsonl"

    # ── 存储 ─────────────────────────────────────────────────────────
    def _load(self) -> list[dict]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except OSError as e:
            logger.warning("[wish] 读清单失败：%s", type(e).__name__)
            return []
        items: list[dict] = []
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return items

    def _append(self, record: dict) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            return True
        except OSError as e:
            logger.warning("[wish] 写清单失败：%s", type(e).__name__)
            return False

    def _recent_same(self, tool_name: str, days: int) -> dict | None:
        cutoff = time.time() - days * 86400
        key = tool_name.strip().casefold()
        for item in reversed(self._load()):
            if item.get("tool", "").strip().casefold() != key:
                continue
            if float(item.get("ts") or 0) < cutoff:
                return None
            return item
        return None

    def _today_count(self) -> int:
        today = time.strftime("%Y-%m-%d")
        return sum(1 for item in self._load() if item.get("date") == today)

    # ── 通知主人 ─────────────────────────────────────────────────────
    async def _notify_owner(self, tool_name: str, why: str) -> bool:
        if not bool(self.conf.get("notify", True)):
            return False
        session = str(self.conf.get("owner_session") or "").strip()
        if not session:
            logger.info("[wish] 没配 owner_session，跳过提醒")
            return False
        text = f"我想学个新本事：{tool_name}"
        if why:
            text += f"\n（{why}）"
        try:
            await self.context.send_message(session, MessageChain([Plain(text)]))
            return True
        except Exception as e:  # noqa: BLE001
            logger.warning("[wish] 给主人发提醒失败：%s", type(e).__name__)
            return False

    # ── 工具 ─────────────────────────────────────────────────────────
    @filter.llm_tool(name="request_tool")
    async def request_tool(
        self,
        event: AstrMessageEvent,
        tool_name: str,
        why: str = "",
        example: str = "",
    ) -> str:
        """你想要一种现在没有的能力时，用这个工具把它记下来。
        比如「想查天气」「想把长回复念成语音」「想查快递到哪了」「想记住主人的作息表」——
        只要你觉得有了它你能做得更好，就先记下来，然后在聊天里跟主人提一句。
        别用它记「想要更多记忆」这种已经有能力的东西，也别一次列十几条。

        Args:
            tool_name(string): 你想要的能力，一句话说清，比如「查天气」「查快递」
            why(string): 为什么想要它、你打算拿它做什么
            example(string): 用起来大概是什么样，比如「主人问明天热不热，我能直接说温度和要不要带伞」
        """
        name = str(tool_name or "").strip()
        if not name:
            return "你想学的东西还没说名字，再说一次？"
        if len(name) > 40:
            name = name[:40]

        dedupe_days = max(1, int(self.conf.get("dedupe_days", 3) or 3))
        same = self._recent_same(name, dedupe_days)
        if same is not None:
            return (
                f"「{name}」你前两天已经记过了（{same.get('date')}），主人那边应该看到了，"
                "别重复记，等他有空回你。"
            )

        limit = max(1, int(self.conf.get("daily_limit", 5) or 5))
        if self._today_count() >= limit:
            return "今天记的愿望已经够多了，明天再记吧，别一次要太多。"

        record = {
            "ts": time.time(),
            "date": time.strftime("%Y-%m-%d"),
            "time": time.strftime("%H:%M"),
            "tool": name,
            "why": str(why or "").strip()[:300],
            "example": str(example or "").strip()[:300],
            "session": str(getattr(event, "unified_msg_origin", "") or ""),
            "sender": str(getattr(event, "get_sender_id", lambda: "")() or ""),
        }
        ok = self._append(record)
        notified = await self._notify_owner(name, record["why"]) if ok else False

        if not ok:
            return "清单没写进去（文件打不开），你先在聊天里跟主人说一声吧。"
        tail = "也戳了主人一下。" if notified else "记得在聊天里跟主人提一句。"
        return f"记下了：想要「{name}」——{record['why'] or '没写原因'}。{tail}"

    @filter.command("愿望")
    async def show_wishes(self, event: AstrMessageEvent):
        """看看她最近许的愿望（只给主人看）"""
        try:
            allowed = bool(event.is_admin())
        except Exception as e:  # noqa: BLE001
            logger.warning("[wish] 管理员判定失败，按无权限处理：%s", type(e).__name__)
            allowed = False
        if not allowed:
            yield event.plain_result("这个只有主人能看。")
            return
        items = self._load()[-SHOW_LIMIT:]
        if not items:
            yield event.plain_result("她还没许过愿。")
            return
        yield event.plain_result(render_wishes(items))


def render_wishes(items: list[dict], limit: int = SHOW_LIMIT, why_show: int = WHY_SHOW) -> str:
    """把愿望条目渲染成一段纯文本（纯函数，方便离线自测）。"""
    rows = items[-limit:]
    lines = [f"她最近想要的（新→旧，最多 {limit} 条）："]
    for item in reversed(rows):
        why = str(item.get("why") or "没写原因").replace("\n", " ").strip()
        tool = str(item.get("tool") or "（没说名字）")
        lines.append(f"[{item.get('date')} {item.get('time')}] {tool}（{why[:why_show]}）")
    return "\n".join(lines)