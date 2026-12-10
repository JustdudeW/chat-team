import os
os.environ["TCL_LIBRARY"] = r"C:\Users\aydar\AppData\Local\Programs\Python\Python313\tcl\tcl8.6"
os.environ["TK_LIBRARY"] = r"C:\Users\aydar\AppData\Local\Programs\Python\Python313\tcl\tk8.6"

import asyncio
import json
import os
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import websockets

HISTORY_FILE = "servers.json"

class AdvancedWSClient:
    def __init__(self, root):
        self.root = root
        self.root.title("Универсальный WebSocket-клиент")
        self.root.geometry("720x540")

        self.ws = None
        self.loop = None
        self.is_connected = False
        self.saved_servers = self.load_servers()

        self.build_ui()

    def load_servers(self):
        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return ["ws://127.0.0.1:5000/ws"]

    def save_server(self, url):
        if url not in self.saved_servers:
            self.saved_servers.insert(0, url)
            self.url_combo["values"] = self.saved_servers
            try:
                with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                    json.dump(self.saved_servers, f, ensure_ascii=False, indent=2)
            except Exception:
                pass

    def build_ui(self):
        # 1. Верхняя панель: выбор/ввод сервера
        top_frame = tk.Frame(self.root, padx=10, pady=10, bg="#f0f2f5")
        top_frame.pack(fill=tk.X)

        tk.Label(top_frame, text="Сервер:", bg="#f0f2f5", font=("Arial", 10, "bold")).pack(side=tk.LEFT)

        self.url_combo = ttk.Combobox(top_frame, values=self.saved_servers, font=("Arial", 10))
        self.url_combo.set(self.saved_servers[0])
        self.url_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8, ipady=2)

        self.connect_btn = tk.Button(top_frame, text="Подключиться", command=self.toggle_connection, bg="#0066cc", fg="white", font=("Arial", 10, "bold"))
        self.connect_btn.pack(side=tk.RIGHT)

        # 2. Панель настроек формата сообщений
        settings_frame = tk.Frame(self.root, padx=10, pady=5, bg="#e9ecef")
        settings_frame.pack(fill=tk.X)

        self.mode_var = tk.StringVar(value="text")
        tk.Label(settings_frame, text="Режим отправки:", bg="#e9ecef", font=("Arial", 9, "bold")).pack(side=tk.LEFT)
        tk.Radiobutton(settings_frame, text="Обычный текст", variable=self.mode_var, value="text", bg="#e9ecef", command=self.toggle_mode).pack(side=tk.LEFT, padx=5)
        tk.Radiobutton(settings_frame, text="JSON (Имя + Текст)", variable=self.mode_var, value="json", bg="#e9ecef", command=self.toggle_mode).pack(side=tk.LEFT, padx=5)

        tk.Label(settings_frame, text="Ваше имя:", bg="#e9ecef", font=("Arial", 9)).pack(side=tk.LEFT, padx=(15, 3))
        self.name_entry = tk.Entry(settings_frame, width=15, state=tk.DISABLED)
        self.name_entry.insert(0, "Гость")
        self.name_entry.pack(side=tk.LEFT)

        # 3. Статус и кнопка очистки
        status_frame = tk.Frame(self.root, padx=10, pady=4)
        status_frame.pack(fill=tk.X)

        self.status_label = tk.Label(status_frame, text="Статус: Отключено", fg="#dc3545", font=("Arial", 9, "bold"))
        self.status_label.pack(side=tk.LEFT)

        tk.Button(status_frame, text="Очистить окно", command=self.clear_log, font=("Arial", 8)).pack(side=tk.RIGHT)

        # 4. Окно сообщений
        self.chat_area = scrolledtext.ScrolledText(self.root, state=tk.DISABLED, wrap=tk.WORD, font=("Consolas", 10))
        self.chat_area.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        # 5. Нижняя панель отправки
        bottom_frame = tk.Frame(self.root, padx=10, pady=10)
        bottom_frame.pack(fill=tk.X)

        self.msg_entry = tk.Entry(bottom_frame, state=tk.DISABLED, font=("Arial", 10))
        self.msg_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)
        self.msg_entry.bind("<Return>", lambda e: self.send_message())

        self.send_btn = tk.Button(bottom_frame, text="Отправить", command=self.send_message, state=tk.DISABLED, bg="#28a745", fg="white", font=("Arial", 10, "bold"))
        self.send_btn.pack(side=tk.RIGHT, padx=(8, 0))

    def toggle_mode(self):
        if self.mode_var.get() == "json":
            self.name_entry.config(state=tk.NORMAL)
        else:
            self.name_entry.config(state=tk.DISABLED)

    def clear_log(self):
        self.chat_area.config(state=tk.NORMAL)
        self.chat_area.delete(1.0, tk.END)
        self.chat_area.config(state=tk.DISABLED)

    def log(self, text):
        self.chat_area.config(state=tk.NORMAL)
        self.chat_area.insert(tk.END, text + "\n")
        self.chat_area.see(tk.END)
        self.chat_area.config(state=tk.DISABLED)

    def toggle_connection(self):
        if not self.is_connected:
            url = self.url_combo.get().strip()
            if not url.startswith(("ws://", "wss://")):
                messagebox.showwarning("Неверный адрес", "Адрес должен начинаться с ws:// или wss://")
                return
            self.start_connection(url)
        else:
            self.disconnect()

    def start_connection(self, url):
        self.connect_btn.config(state=tk.DISABLED, text="Подключение...")
        self.url_combo.config(state=tk.DISABLED)
        threading.Thread(target=self.run_ws_loop, args=(url,), daemon=True).start()

    def run_ws_loop(self, url):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self.ws_worker(url))

    async def ws_worker(self, url):
        try:
            async with websockets.connect(url) as websocket:
                self.ws = websocket
                self.is_connected = True
                self.root.after(0, self.on_connected, url)

                async for message in websocket:
                    # Пробуем красиво отформатировать, если сервер прислал JSON
                    formatted = self.format_incoming(message)
                    self.root.after(0, self.log, f"[Сервер]: {formatted}")

        except websockets.exceptions.ConnectionClosed as e:
            self.root.after(0, self.log, f"[Система]: Соединение закрыто (код {e.code})")
        except Exception as e:
            self.root.after(0, self.log, f"[Ошибка]: {e}")
        finally:
            self.is_connected = False
            self.ws = None
            self.root.after(0, self.on_disconnected)

    def format_incoming(self, raw_msg):
        try:
            data = json.loads(raw_msg)
            return json.dumps(data, ensure_ascii=False)
        except Exception:
            return raw_msg

    def on_connected(self, url):
        self.save_server(url)
        self.status_label.config(text=f"Статус: Подключено к {url}", fg="#28a745")
        self.connect_btn.config(state=tk.NORMAL, text="Отключиться", bg="#dc3545")
        self.msg_entry.config(state=tk.NORMAL)
        self.send_btn.config(state=tk.NORMAL)
        self.log(f"[Система]: Успешное подключение к {url}")

    def on_disconnected(self):
        self.status_label.config(text="Статус: Отключено", fg="#dc3545")
        self.connect_btn.config(state=tk.NORMAL, text="Подключиться", bg="#0066cc")
        self.url_combo.config(state=tk.NORMAL)
        self.msg_entry.config(state=tk.DISABLED)
        self.send_btn.config(state=tk.DISABLED)

    def disconnect(self):
        if self.ws and self.loop:
            asyncio.run_coroutine_threadsafe(self.ws.close(), self.loop)

    def send_message(self):
        text = self.msg_entry.get().strip()
        if not text or not self.ws or not self.loop:
            return

        if self.mode_var.get() == "json":
            username = self.name_entry.get().strip() or "Гость"
            payload = json.dumps({"user": username, "text": text}, ensure_ascii=False)
        else:
            payload = text

        asyncio.run_coroutine_threadsafe(self.ws.send(payload), self.loop)
        self.log(f"[Вы]: {payload}")
        self.msg_entry.delete(0, tk.END)

if __name__ == "__main__":
    root = tk.Tk()
    app = AdvancedWSClient(root)
    root.mainloop()
