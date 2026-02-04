import hashlib
import json
import os
import sqlite3
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from tkinter import messagebox, scrolledtext, ttk

import requests

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass


DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
MAIN_PATH = os.path.join(DATA_DIR, "main.txt")
INSIGHTS_PATH = os.path.join(DATA_DIR, "insights.txt")
CACHE_PATH = os.path.join(DATA_DIR, "cache.sqlite")


def ensure_storage():
    os.makedirs(DATA_DIR, exist_ok=True)
    for path in (MAIN_PATH, INSIGHTS_PATH):
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("")


@dataclass
class AppConfig:
    api_key: str
    base_url: str
    model_id: str
    timeout: int

    @staticmethod
    def from_env() -> "AppConfig":
        return AppConfig(
            api_key=os.getenv("LLM_API_KEY", ""),
            base_url=os.getenv(
                "LLM_BASE_URL", "https://api.deepinfra.com/v1/openai/chat/completions"
            ),
            model_id=os.getenv("LLM_MODEL", "openai/gpt-oss-120b"),
            timeout=int(os.getenv("LLM_TIMEOUT", "60")),
        )


class CacheStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cache (
                    cache_key TEXT PRIMARY KEY,
                    response TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def get(self, cache_key: str):
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "SELECT response FROM cache WHERE cache_key = ?",
                (cache_key,),
            )
            row = cur.fetchone()
            return row[0] if row else None

    def set(self, cache_key: str, response: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cache (cache_key, response, created_at) VALUES (?, ?, ?)",
                (cache_key, response, time.time()),
            )
            conn.commit()

    def clear(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM cache")
            conn.commit()


class FilosofiaApp:
    def __init__(self, root: tk.Tk):
        ensure_storage()
        self.root = root
        self.config = AppConfig.from_env()
        self.cache = CacheStore(CACHE_PATH)

        self.root.title("Filosofia · Cached LLM")
        self.root.geometry("1200x800")
        self.root.configure(bg="#f6f7fb")

        self._setup_style()
        self._build_ui()
        self._load_context()

    def _setup_style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background="#f6f7fb", borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            font=("Segoe UI", 10, "bold"),
            padding=[18, 10],
            background="#e9ecf2",
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#ffffff"), ("!selected", "#e9ecf2")],
            foreground=[("selected", "#0f172a"), ("!selected", "#475569")],
        )
        style.configure("TButton", font=("Segoe UI", 10, "bold"))
        style.configure("Secondary.TButton", background="#e2e8f0")

    def _build_ui(self):
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        self.chat_tab = tk.Frame(self.notebook, bg="#ffffff")
        self.context_tab = tk.Frame(self.notebook, bg="#ffffff")
        self.insights_tab = tk.Frame(self.notebook, bg="#ffffff")
        self.settings_tab = tk.Frame(self.notebook, bg="#ffffff")

        self.notebook.add(self.chat_tab, text="💬 Chat")
        self.notebook.add(self.context_tab, text="📘 Context")
        self.notebook.add(self.insights_tab, text="✨ Insights")
        self.notebook.add(self.settings_tab, text="⚙️ Settings")

        self._build_chat_tab()
        self._build_context_tab()
        self._build_insights_tab()
        self._build_settings_tab()

    def _build_chat_tab(self):
        wrapper = tk.Frame(self.chat_tab, bg="#ffffff")
        wrapper.pack(fill=tk.BOTH, expand=True, padx=16, pady=16)

        self.chat_text = scrolledtext.ScrolledText(
            wrapper,
            wrap=tk.WORD,
            bg="#f8fafc",
            fg="#0f172a",
            font=("Segoe UI", 10),
            relief=tk.FLAT,
            height=20,
        )
        self.chat_text.pack(fill=tk.BOTH, expand=True, pady=(0, 12))
        self.chat_text.tag_config("user", foreground="#1d4ed8", font=("Segoe UI", 10, "bold"))
        self.chat_text.tag_config("assistant", foreground="#0f172a", font=("Segoe UI", 10))
        self.chat_text.tag_config("system", foreground="#64748b", font=("Segoe UI", 9, "italic"))
        self.chat_text.config(state=tk.DISABLED)

        input_frame = tk.Frame(wrapper, bg="#ffffff")
        input_frame.pack(fill=tk.X)

        self.input_text = tk.Text(
            input_frame,
            height=4,
            wrap=tk.WORD,
            font=("Segoe UI", 10),
            bg="#ffffff",
            relief=tk.SOLID,
            borderwidth=1,
        )
        self.input_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.input_text.bind("<Control-Return>", lambda _: self._send_message())

        button_frame = tk.Frame(input_frame, bg="#ffffff")
        button_frame.pack(side=tk.LEFT, padx=(12, 0))

        self.send_btn = tk.Button(
            button_frame,
            text="Send",
            command=self._send_message,
            bg="#1d4ed8",
            fg="#ffffff",
            activebackground="#1e40af",
            relief=tk.FLAT,
            padx=20,
            pady=8,
            cursor="hand2",
        )
        self.send_btn.pack(fill=tk.X)

        self.clear_chat_btn = tk.Button(
            button_frame,
            text="Clear",
            command=self._clear_chat,
            bg="#e2e8f0",
            fg="#0f172a",
            relief=tk.FLAT,
            padx=20,
            pady=8,
            cursor="hand2",
        )
        self.clear_chat_btn.pack(fill=tk.X, pady=(8, 0))

        options_frame = tk.Frame(wrapper, bg="#ffffff")
        options_frame.pack(fill=tk.X, pady=(12, 0))

        self.cache_var = tk.BooleanVar(value=True)
        self.insight_var = tk.BooleanVar(value=True)
        self.temp_var = tk.DoubleVar(value=0.7)

        tk.Checkbutton(
            options_frame,
            text="Use cache",
            variable=self.cache_var,
            bg="#ffffff",
            fg="#0f172a",
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT)

        tk.Checkbutton(
            options_frame,
            text="Auto-insight",
            variable=self.insight_var,
            bg="#ffffff",
            fg="#0f172a",
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT, padx=(16, 0))

        ttk.Label(options_frame, text="Temperature", background="#ffffff").pack(
            side=tk.LEFT, padx=(24, 8)
        )
        ttk.Scale(
            options_frame,
            from_=0.0,
            to=1.0,
            variable=self.temp_var,
            length=200,
        ).pack(side=tk.LEFT)

        self.status_label = tk.Label(
            wrapper,
            text="Ready",
            bg="#f1f5f9",
            fg="#475569",
            anchor="w",
            padx=12,
            pady=6,
            font=("Segoe UI", 9),
        )
        self.status_label.pack(fill=tk.X, pady=(12, 0))

    def _build_context_tab(self):
        frame = tk.Frame(self.context_tab, bg="#ffffff")
        frame.pack(fill=tk.BOTH, expand=True, padx=16, pady=16)

        self.context_editor = scrolledtext.ScrolledText(
            frame,
            wrap=tk.WORD,
            bg="#f8fafc",
            fg="#0f172a",
            font=("Segoe UI", 10),
            relief=tk.FLAT,
        )
        self.context_editor.pack(fill=tk.BOTH, expand=True, pady=(0, 12))

        btn_frame = tk.Frame(frame, bg="#ffffff")
        btn_frame.pack(fill=tk.X)

        tk.Button(
            btn_frame,
            text="Save",
            command=self._save_context,
            bg="#1d4ed8",
            fg="#ffffff",
            relief=tk.FLAT,
            padx=18,
            pady=6,
        ).pack(side=tk.LEFT)
        tk.Button(
            btn_frame,
            text="Reload",
            command=self._load_context,
            bg="#e2e8f0",
            fg="#0f172a",
            relief=tk.FLAT,
            padx=18,
            pady=6,
        ).pack(side=tk.LEFT, padx=(8, 0))

    def _build_insights_tab(self):
        frame = tk.Frame(self.insights_tab, bg="#ffffff")
        frame.pack(fill=tk.BOTH, expand=True, padx=16, pady=16)

        self.insights_editor = scrolledtext.ScrolledText(
            frame,
            wrap=tk.WORD,
            bg="#f8fafc",
            fg="#0f172a",
            font=("Segoe UI", 10),
            relief=tk.FLAT,
        )
        self.insights_editor.pack(fill=tk.BOTH, expand=True, pady=(0, 12))

        btn_frame = tk.Frame(frame, bg="#ffffff")
        btn_frame.pack(fill=tk.X)

        tk.Button(
            btn_frame,
            text="Refresh",
            command=self._load_insights,
            bg="#1d4ed8",
            fg="#ffffff",
            relief=tk.FLAT,
            padx=18,
            pady=6,
        ).pack(side=tk.LEFT)
        tk.Button(
            btn_frame,
            text="Clear",
            command=self._clear_insights,
            bg="#e2e8f0",
            fg="#0f172a",
            relief=tk.FLAT,
            padx=18,
            pady=6,
        ).pack(side=tk.LEFT, padx=(8, 0))

    def _build_settings_tab(self):
        frame = tk.Frame(self.settings_tab, bg="#ffffff")
        frame.pack(fill=tk.BOTH, expand=True, padx=16, pady=16)

        def add_row(label, value, row):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=8)
            entry = tk.Entry(frame, width=60)
            entry.insert(0, value)
            entry.grid(row=row, column=1, sticky="w", pady=8)
            return entry

        self.entry_api_key = add_row("API Key (env: LLM_API_KEY)", self.config.api_key, 0)
        self.entry_base_url = add_row("Base URL (env: LLM_BASE_URL)", self.config.base_url, 1)
        self.entry_model = add_row("Model (env: LLM_MODEL)", self.config.model_id, 2)
        self.entry_timeout = add_row("Timeout seconds (env: LLM_TIMEOUT)", str(self.config.timeout), 3)

        btn_frame = tk.Frame(frame, bg="#ffffff")
        btn_frame.grid(row=4, column=0, columnspan=2, sticky="w", pady=(12, 0))

        tk.Button(
            btn_frame,
            text="Apply",
            command=self._apply_settings,
            bg="#1d4ed8",
            fg="#ffffff",
            relief=tk.FLAT,
            padx=18,
            pady=6,
        ).pack(side=tk.LEFT)

        tk.Button(
            btn_frame,
            text="Clear cache",
            command=self._clear_cache,
            bg="#e2e8f0",
            fg="#0f172a",
            relief=tk.FLAT,
            padx=18,
            pady=6,
        ).pack(side=tk.LEFT, padx=(8, 0))

    def _load_context(self):
        with open(MAIN_PATH, "r", encoding="utf-8") as handle:
            content = handle.read()
        self.context_editor.delete(1.0, tk.END)
        self.context_editor.insert(tk.END, content)

    def _save_context(self):
        with open(MAIN_PATH, "w", encoding="utf-8") as handle:
            handle.write(self.context_editor.get(1.0, tk.END).strip())
        messagebox.showinfo("Saved", "Context saved to main.txt")

    def _load_insights(self):
        with open(INSIGHTS_PATH, "r", encoding="utf-8") as handle:
            content = handle.read()
        self.insights_editor.delete(1.0, tk.END)
        self.insights_editor.insert(tk.END, content)

    def _clear_insights(self):
        if messagebox.askyesno("Confirm", "Clear all insights?"):
            with open(INSIGHTS_PATH, "w", encoding="utf-8") as handle:
                handle.write("")
            self._load_insights()

    def _clear_cache(self):
        self.cache.clear()
        messagebox.showinfo("Cache", "Cache cleared.")

    def _apply_settings(self):
        self.config = AppConfig(
            api_key=self.entry_api_key.get().strip(),
            base_url=self.entry_base_url.get().strip(),
            model_id=self.entry_model.get().strip(),
            timeout=int(self.entry_timeout.get().strip() or 60),
        )
        self._set_status("Settings applied.")

    def _clear_chat(self):
        self.chat_text.config(state=tk.NORMAL)
        self.chat_text.delete(1.0, tk.END)
        self.chat_text.config(state=tk.DISABLED)

    def _set_status(self, text: str):
        self.status_label.config(text=text)

    def _send_message(self):
        message = self.input_text.get(1.0, tk.END).strip()
        if not message:
            messagebox.showwarning("Empty", "Write something first.")
            return

        self.input_text.config(state=tk.DISABLED)
        self.send_btn.config(state=tk.DISABLED)

        self._append_chat("You", message, tag="user")
        self._append_chat("System", "Thinking…", tag="system")
        self._set_status("Thinking…")

        thread = threading.Thread(target=self._process_message, args=(message,))
        thread.daemon = True
        thread.start()

    def _append_chat(self, speaker: str, text: str, tag: str):
        self.chat_text.config(state=tk.NORMAL)
        self.chat_text.insert(tk.END, f"\n{speaker}: ", tag)
        self.chat_text.insert(tk.END, f"{text}\n")
        self.chat_text.see(tk.END)
        self.chat_text.config(state=tk.DISABLED)

    def _process_message(self, message: str):
        try:
            with open(MAIN_PATH, "r", encoding="utf-8") as handle:
                main_context = handle.read()
            with open(INSIGHTS_PATH, "r", encoding="utf-8") as handle:
                insights = handle.read()

            system_prompt = (
                "You are a philosophical interlocutor. Reflect the user's mind, but challenge gently.\n"
                "Speak in natural paragraphs, avoid lists, and keep a thoughtful tone.\n\n"
                f"CONTEXT:\n{main_context}\n{insights}\n"
            )

            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": message},
            ]

            temperature = float(self.temp_var.get())
            cache_key = self._build_cache_key(messages, temperature)

            if self.cache_var.get():
                cached = self.cache.get(cache_key)
            else:
                cached = None

            if cached:
                response_text = cached
                cache_hit = True
            else:
                response_text = self._call_api(messages, temperature)
                if self.cache_var.get() and response_text:
                    self.cache.set(cache_key, response_text)
                cache_hit = False

            self.root.after(0, lambda: self._replace_thinking(response_text, cache_hit))

            if self.insight_var.get():
                insight = self._generate_insight(message, main_context, insights)
                if insight and "IGNORAR" not in insight.upper():
                    with open(INSIGHTS_PATH, "a", encoding="utf-8") as handle:
                        handle.write(f"\n{insight.strip()}")
                    self.root.after(0, self._load_insights)

        except Exception as exc:
            self.root.after(0, lambda: messagebox.showerror("Error", str(exc)))
        finally:
            self.root.after(0, self._reset_input)

    def _replace_thinking(self, response_text: str, cache_hit: bool):
        self.chat_text.config(state=tk.NORMAL)
        self.chat_text.delete("end-2l", "end")
        label = "Assistant (cached)" if cache_hit else "Assistant"
        self.chat_text.insert(tk.END, f"\n{label}: ", "assistant")
        self.chat_text.insert(tk.END, f"{response_text}\n")
        self.chat_text.config(state=tk.DISABLED)
        self.chat_text.see(tk.END)
        self._set_status("Ready")

    def _reset_input(self):
        self.input_text.config(state=tk.NORMAL)
        self.send_btn.config(state=tk.NORMAL)
        self.input_text.delete(1.0, tk.END)
        self.input_text.focus()

    def _build_cache_key(self, messages, temperature: float):
        payload = json.dumps(
            {"model": self.config.model_id, "temperature": temperature, "messages": messages},
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _call_api(self, messages, temperature: float):
        if not self.config.api_key:
            raise ValueError("Missing API key. Set LLM_API_KEY in your environment.")

        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.config.model_id,
            "messages": messages,
            "temperature": temperature,
        }
        response = requests.post(
            self.config.base_url,
            json=payload,
            headers=headers,
            timeout=self.config.timeout,
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]

    def _generate_insight(self, message: str, main: str, insights: str):
        insight_prompt = (
            "You are a silent observer. Detect if the user expressed something fundamentally new."
            "If new, summarize in one dense sentence. If not, reply with 'IGNORAR'.\n"
            f"BASE:\n{main}\n{insights}\n"
        )
        messages = [
            {"role": "system", "content": insight_prompt},
            {"role": "user", "content": message},
        ]
        return self._call_api(messages, temperature=0.3)


if __name__ == "__main__":
    ensure_storage()
    root = tk.Tk()
    app = FilosofiaApp(root)
    root.mainloop()
