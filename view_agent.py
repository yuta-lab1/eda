import json
import os
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime, timezone
from pathlib import Path
from tkinter import ttk

ROOT = Path(__file__).resolve().parent
AUDIT_DIR = ROOT / "audit"
REFRESH_MS = 500

BACKGROUND = "#ffffff"
CARD = "#f2f2f2"
CARD_ACTIVE = "#dbeafe"
BLUE = "#15539c"
CARD_ERROR = "#bdbdbd"
TEXT = "#111111"
MUTED = "#404040"
ERROR = "#000000"
FONT = "Meiryo UI"


def enable_windows_dpi_awareness() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


class AgentWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("eda | Agent status")
        self.root.geometry("1280x900")
        self.root.minsize(640, 520)
        self.root.configure(bg=BACKGROUND)
        self.zoom = 1.0
        self.log_signature = None
        self.last_update = None
        self.activity = ""
        self.fonts = {
            "title": tkfont.Font(root=root, family=FONT, size=28, weight="bold"),
            "status": tkfont.Font(root=root, family=FONT, size=15),
            "section": tkfont.Font(root=root, family=FONT, size=16, weight="bold"),
            "card_title": tkfont.Font(root=root, family=FONT, size=21, weight="bold"),
            "body": tkfont.Font(root=root, family=FONT, size=15),
        }
        root.bind_all("<Control-minus>", self._zoom_out)
        root.bind_all("<Control-plus>", self._zoom_in)
        root.bind_all("<Control-equal>", self._zoom_in)
        root.bind_all("<Control-0>", self._zoom_reset)

        header = tk.Frame(root, bg=BACKGROUND, padx=28, pady=22)
        header.pack(fill="x")
        header.columnconfigure(1, weight=1)
        tk.Label(
            header, text="eda", bg=BACKGROUND, fg=TEXT,
            font=self.fonts["title"],
        ).grid(row=0, column=0, sticky="w")
        self.status = tk.Label(
            header, text="監査ログを確認中", bg=BACKGROUND, fg=MUTED,
            font=self.fonts["status"], anchor="e", justify="right",
        )
        self.status.grid(row=0, column=1, sticky="ew", padx=(12, 0))
        self.status.bind("<Configure>", lambda event: self.status.configure(wraplength=max(1, event.width)))

        summary = tk.Frame(root, bg="#e6e6e6", padx=22, pady=16,
                           highlightthickness=1, highlightbackground="#777777")
        summary.pack(fill="x", padx=20, pady=(0, 10))
        summary_header = tk.Frame(summary, bg="#e6e6e6")
        summary_header.pack(fill="x")
        summary_header.columnconfigure(0, weight=1)
        heading = tk.Label(
            summary_header, text="最新の観測と LLM 呼び出し", bg="#e6e6e6", fg=TEXT,
            font=self.fonts["section"], anchor="w", justify="left",
        )
        heading.grid(row=0, column=0, sticky="ew")
        self.timestamp = tk.Label(
            summary_header, bg="#e6e6e6", fg=MUTED, font=self.fonts["status"],
        )
        self.timestamp.grid(row=0, column=1, sticky="ne")
        heading.bind("<Configure>", lambda event: heading.configure(wraplength=max(1, event.width)))

        body = tk.Frame(summary)
        body.pack(fill="x", pady=(8, 0))
        self.summary_text = tk.Text(
            body, height=5, width=1, wrap="char", bg=CARD, fg=TEXT,
            font=self.fonts["body"], relief="flat", padx=8, pady=4, state="disabled",
        )
        bar = ttk.Scrollbar(body, orient="vertical", command=self.summary_text.yview)
        bar.pack(side="right", fill="y")
        self.summary_text.configure(yscrollcommand=bar.set)
        self.summary_text.pack(fill="x", expand=True)
        self.root.bind("<Configure>", self._size_summary, add=True)

        self.canvas = tk.Canvas(root, bg=BACKGROUND, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(root, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.cards_frame = tk.Frame(self.canvas, bg=BACKGROUND, padx=16, pady=4)
        self.window_id = self.canvas.create_window((0, 0), window=self.cards_frame, anchor="nw")
        self.cards_frame.bind("<Configure>", self._update_scroll_region)
        self.canvas.bind("<Configure>", self._resize_cards)
        self.cards: dict[str, dict[str, tk.Widget]] = {}

        self.tool_error = ""
        try:
            from loop import load_tools

            tools = load_tools(ROOT / "tools")
        except Exception as error:
            self.tool_error = f"Tool 読込エラー: {type(error).__name__}"
            tools = ()

        for tool in tools:
            self._add_card(tool.name, tool.name, tool.description, is_error=False)
        self._add_card("__error__", "エラー", "最新ログでエラーが発生しました", is_error=True)
        self.refresh()

    def _add_card(self, key: str, name: str, description: str, *, is_error: bool) -> None:
        card = tk.Frame(
            self.cards_frame, bg=CARD, padx=22, pady=22,
            highlightthickness=2, highlightbackground="#777777",
        )
        title_row = tk.Frame(card, bg=CARD)
        title_row.pack(fill="x")
        title = tk.Label(
            title_row, text=name, bg=CARD, fg=TEXT,
            font=self.fonts["card_title"], anchor="w",
        )
        title.pack(side="left", fill="x", expand=True)
        robot = self._robot_icon(title_row) if not is_error else None
        details = tk.Label(
            card, text=description, bg=CARD, fg=MUTED,
            font=self.fonts["body"], justify="left", anchor="nw", wraplength=440,
        )
        details.pack(fill="x", pady=(10, 0))
        self.cards[key] = {"frame": card, "title": title, "row": title_row, "details": details, "robot": robot}

    @staticmethod
    def _robot_icon(parent: tk.Widget) -> tk.Canvas:
        icon = tk.Canvas(parent, width=64, height=58, bg=CARD, highlightthickness=0)
        icon.create_line(32, 6, 32, 14, fill=BLUE, width=4, tags="stroke")
        icon.create_oval(26, 0, 38, 12, fill=BLUE, outline="")
        icon.create_rectangle(10, 18, 54, 49, fill=BLUE, outline="")
        icon.create_rectangle(19, 14, 45, 53, fill=BLUE, outline="")
        icon.create_oval(20, 26, 27, 33, fill="#ffffff", outline="")
        icon.create_oval(37, 26, 44, 33, fill="#ffffff", outline="")
        icon.create_line(23, 43, 41, 43, fill="#ffffff", width=4, tags="stroke")
        return icon

    def _resize_cards(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self.window_id, width=event.width)
        self._layout_cards(event.width)

    def _size_summary(self, event=None) -> None:
        if event is not None and event.widget != self.root:
            return
        line_height = self.fonts["body"].metrics("linespace")
        rows = max(2, min(7, int(self.root.winfo_height() * 0.23 / line_height)))
        if int(self.summary_text.cget("height")) != rows:
            self.summary_text.configure(height=rows)

    def _layout_cards(self, viewport_width: int) -> None:
        width = max(1, viewport_width - 32)
        padding = round(22 * self.zoom)
        columns = max(1, min(3, len(self.cards), width // max(1, round(380 * self.zoom))))
        wrap = max(60, width // columns - 2 * padding - 18)
        for index, card in enumerate(self.cards.values()):
            card["frame"].configure(padx=padding, pady=padding)
            card["details"].configure(wraplength=wrap)
            card["title"].configure(wraplength=max(60, wrap - round(64 * self.zoom)))
            card["frame"].grid(row=index // columns, column=index % columns,
                               padx=6, pady=6, sticky="nsew")
        for column in range(3):
            used = column < columns
            self.cards_frame.grid_columnconfigure(column, weight=int(used), uniform="cards" if used else "")

    def _update_scroll_region(self, _event: tk.Event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _apply_zoom(self) -> None:
        sizes = {"title": 28, "status": 15, "section": 16, "card_title": 21, "body": 15}
        for name, size in sizes.items():
            self.fonts[name].configure(size=round(size * self.zoom))

        for card in self.cards.values():
            icon = card["robot"]
            if icon is not None:
                new_width = round(64 * self.zoom)
                factor = new_width / float(icon.cget("width"))
                icon.scale("all", 0, 0, factor, factor)
                icon.itemconfigure("stroke", width=max(1, round(4 * self.zoom)))
                icon.configure(width=new_width, height=round(58 * self.zoom))
        self._layout_cards(self.canvas.winfo_width())
        self._size_summary()

    def _zoom_in(self, _event: tk.Event | None = None) -> str:
        self.zoom = min(1.6, self.zoom + 0.1)
        self._apply_zoom()
        return "break"

    def _zoom_out(self, _event: tk.Event | None = None) -> str:
        self.zoom = max(0.7, self.zoom - 0.1)
        self._apply_zoom()
        return "break"

    def _zoom_reset(self, _event: tk.Event | None = None) -> str:
        self.zoom = 1.0
        self._apply_zoom()
        return "break"

    @staticmethod
    def _robot_icon_visible(card: dict[str, tk.Widget], visible: bool) -> None:
        robot = card["robot"]
        if robot is not None:
            if visible:
                robot.pack(side="right")
            else:
                robot.pack_forget()

    def _set_highlight(self, active_name: str | None, *, pending: bool) -> None:
        for name, card in self.cards.items():
            active = name == active_name
            background, foreground, border = CARD, TEXT, "#777777"
            if active:
                if name == "__error__":
                    background, border = CARD_ERROR, ERROR
                else:
                    background = BLUE if pending else CARD_ACTIVE
                    foreground = "#ffffff" if pending else BLUE
                    border = BLUE
            card["frame"].configure(bg=background, highlightbackground=border)
            card["row"].configure(bg=background)
            card["title"].configure(bg=background, fg=foreground)
            card["details"].configure(bg=background, fg=foreground if active else MUTED)
            icon = card["robot"]
            if icon is not None:
                icon.configure(bg=CARD_ACTIVE if active and pending else background)
                self._robot_icon_visible(card, active)

    def _read_latest(self) -> str:
        try:
            # The UTC prefix in each filename orders the cycles without stat'ing every JSON.
            with os.scandir(AUDIT_DIR) as entries:
                name = max((e.name for e in entries if e.name.endswith(".json")), default=None)
            if name is None:
                return "ログ待機"
            path = AUDIT_DIR / name
            info = path.stat()
            signature = (name, info.st_mtime_ns, info.st_size)
            if self.log_signature != signature:
                with path.open(encoding="utf-8") as stream:
                    record = json.load(stream)
                if not isinstance(record, dict) or not isinstance(record.get("status"), str):
                    return "ログ再読込待ち"
                self._show_record(record, info.st_mtime)
                self.log_signature = signature
        except (OSError, ValueError, RecursionError):
            return "ログ再読込待ち"
        return ""

    @staticmethod
    def _local_time(value):
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()
            except (OSError, OverflowError, ValueError):
                pass
        return None

    def _show_record(self, record: dict, modified: float) -> None:
        start = self._local_time(record.get("started_at"))
        end = self._local_time(record.get("finished_at"))
        self.last_update = end or datetime.fromtimestamp(modified, timezone.utc)
        stamp = (start or self.last_update).astimezone().strftime("%m/%d %H:%M:%S")
        self.timestamp.configure(text=stamp)
        response = record.get("response")
        if isinstance(response, str):
            try:
                response = json.loads(response)
            except ValueError:
                pass
        tool = response.get("tool") if isinstance(response, dict) else None
        tool = tool if isinstance(tool, str) else None
        status = record["status"]
        pending = status == "validated"
        active = None
        if pending or status == "executed":
            active = tool
            label = "対応中" if pending else "最終実行"
            self.activity = f"{label}  {tool or 'Tool 不明'}"
        elif status in {"generation_error", "execution_error", "rejected", "loop_error"}:
            active = "__error__"
            self.activity = "検証で拒否" if status == "rejected" else "エラー発生"
        else:
            self.activity = status
        self._set_highlight(active, pending=pending)

        lines = [f"選択 Tool　{tool or '未確定'}"]
        if isinstance(response, dict) and "args" in response:
            lines.append("引数　" + json.dumps(response["args"], ensure_ascii=False))
        if "result" in record:
            lines.append("実行結果　" + json.dumps(record["result"], ensure_ascii=False))
        if "error" in record:
            lines.append(f"エラー　{record['error']}")
        if start and end:
            lines.append(f"周回の所要時間　{end.timestamp() - start.timestamp():.2f} 秒")
        observation = record.get("observation", "このログには観測結果がありません")
        if not isinstance(observation, str):
            observation = json.dumps(observation, ensure_ascii=False, indent=2)
        lines.extend(("", "観測結果", observation))
        position = self.summary_text.yview()[0]
        self.summary_text.configure(state="normal")
        self.summary_text.delete("1.0", "end")
        self.summary_text.insert("1.0", "\n".join(lines))
        self.summary_text.yview_moveto(position)
        self.summary_text.configure(state="disabled")

    def refresh(self) -> None:
        try:
            note = self._read_latest()
            parts = [self.tool_error, self.activity]
            if self.last_update is not None:
                seconds = max(0, int((datetime.now(timezone.utc) - self.last_update).total_seconds()))
                parts.append(f"最終更新から {seconds} 秒")
            parts.append(note)
            message = "  ·  ".join(part for part in parts if part)
            if self.status.cget("text") != message:
                self.status.configure(text=message)
        finally:
            self.root.after(REFRESH_MS, self.refresh)


def main() -> None:
    enable_windows_dpi_awareness()
    root = tk.Tk()
    AgentWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
