#!/usr/bin/env python3
"""
Nova - AI-style Desktop Virtual Assistant
-----------------------------------------
Type natural-language commands to:
  * get real-time weather            ->  "weather in Chennai"
  * read Wikipedia summaries         ->  "who is Ada Lovelace" / "wikipedia black holes"
  * fetch news headlines             ->  "news" / "news about cricket"
  * set reminders                    ->  "remind me to drink water in 10 minutes"
  * set alarms                       ->  "set alarm for 6:30 am"
  * control system volume            ->  "volume 40" / "volume up" / "mute"
  * look up files                    ->  "find file resume" then "open file 1"
  * chain tasks                      ->  "weather in Delhi and then news about AI"

Install:  pip install wikipedia
Optional: pip install pyttsx3     (spoken replies)
          pip install pycaw comtypes   (volume control on Windows)
Run:      python virtual_assistant.py
"""

import datetime as dt
import os
import platform
import queue
import re
import subprocess
import threading
import time
import tkinter as tk
import urllib.parse
import urllib.request
import json
import xml.etree.ElementTree as ET
from tkinter import ttk, messagebox

try:
    import wikipedia
    wikipedia.set_lang("en")
except ImportError:  # pragma: no cover
    wikipedia = None

try:
    import pyttsx3
except ImportError:  # pragma: no cover
    pyttsx3 = None

DEFAULT_CITY = "Chennai"
OS = platform.system()  # 'Windows', 'Darwin', 'Linux'
UA = {"User-Agent": "NovaAssistant/1.0 (desktop virtual assistant)"}

WEATHER_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "foggy", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow",
    75: "heavy snow", 80: "rain showers", 81: "rain showers", 82: "violent showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "severe thunderstorm",
}


def http_get(url, timeout=10):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ----------------------------------------------------------------------------
# Skills
# ----------------------------------------------------------------------------
class Skills:
    """All the things the assistant can actually do. Each returns a string."""

    def __init__(self, notify):
        self.notify = notify              # callback(kind, payload) -> UI thread
        self.items = []                   # reminders & alarms
        self.lock = threading.Lock()
        self.next_id = 1
        self.last_files = []

    # ---------- weather ----------
    def weather(self, city=""):
        city = city.strip() or DEFAULT_CITY
        try:
            geo = json.loads(http_get(
                "https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                + urllib.parse.quote(city)))
            if not geo.get("results"):
                return f"I couldn't find a place called '{city}'."
            g = geo["results"][0]
            url = (
                "https://api.open-meteo.com/v1/forecast"
                f"?latitude={g['latitude']}&longitude={g['longitude']}"
                "&current=temperature_2m,apparent_temperature,relative_humidity_2m,"
                "weather_code,wind_speed_10m"
                "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
                "&timezone=auto&forecast_days=1"
            )
            d = json.loads(http_get(url))
            c, day = d["current"], d["daily"]
            desc = WEATHER_CODES.get(c["weather_code"], "unsettled")
            place = f"{g['name']}, {g.get('country', '')}".strip(", ")
            rain = day["precipitation_probability_max"][0]
            msg = (
                f"Weather in {place}: {desc}, {c['temperature_2m']}°C "
                f"(feels like {c['apparent_temperature']}°C). "
                f"Humidity {c['relative_humidity_2m']}%, wind {c['wind_speed_10m']} km/h. "
                f"Today: high {day['temperature_2m_max'][0]}°C, "
                f"low {day['temperature_2m_min'][0]}°C, rain chance {rain}%."
            )
            if rain and rain >= 60:
                msg += " Better carry an umbrella!"
            return msg
        except Exception as e:
            return f"I couldn't fetch the weather right now ({e.__class__.__name__}). Check your internet connection."

    # ---------- wikipedia ----------
    def wiki(self, topic):
        if wikipedia is None:
            return "The 'wikipedia' package is missing. Run: pip install wikipedia"
        topic = re.sub(r"^(the|a|an)\s+", "", topic.strip(" ?.!"), flags=re.I)
        if not topic:
            return "What should I look up on Wikipedia?"
        try:
            hits = wikipedia.search(topic, results=3)
            if not hits:
                return f"Wikipedia has nothing for '{topic}'."
            try:
                title = hits[0]
                summary = wikipedia.summary(title, sentences=3, auto_suggest=False)
                page = wikipedia.page(title, auto_suggest=False)
            except wikipedia.DisambiguationError as e:
                title = e.options[0]
                summary = wikipedia.summary(title, sentences=3, auto_suggest=False)
                page = wikipedia.page(title, auto_suggest=False)
            return f"{page.title}\n{summary}\nRead more: {page.url}"
        except wikipedia.PageError:
            return f"I couldn't find a Wikipedia page for '{topic}'."
        except Exception as e:
            return f"Wikipedia lookup failed ({e.__class__.__name__}). Try again in a moment."

    # ---------- news ----------
    def news(self, topic=""):
        topic = topic.strip()
        try:
            if topic:
                url = ("https://news.google.com/rss/search?hl=en-IN&gl=IN&ceid=IN:en&q="
                       + urllib.parse.quote(topic))
            else:
                url = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
            root = ET.fromstring(http_get(url))
            titles = [i.findtext("title") for i in root.iter("item")][:6]
            if not titles:
                return "I couldn't find any headlines."
            head = f"Top headlines about {topic}:" if topic else "Top headlines:"
            return head + "\n" + "\n".join(f"{n}. {t}" for n, t in enumerate(titles, 1))
        except Exception as e:
            return f"I couldn't fetch the news right now ({e.__class__.__name__})."

    # ---------- time ----------
    def now(self):
        n = dt.datetime.now()
        return n.strftime("It's %I:%M %p on %A, %d %B %Y.")

    # ---------- reminders & alarms ----------
    @staticmethod
    def parse_when(text):
        """Return (datetime, readable) from phrases like 'in 10 minutes' or 'at 6:30 pm'."""
        t = text.lower().strip()
        m = re.search(r"in\s+(an?|half an?|\d+(?:\.\d+)?)\s*(second|sec|minute|min|hour|hr|day)s?", t)
        if m:
            q = m.group(1)
            qty = 1 if q in ("a", "an") else 0.5 if q.startswith("half") else float(q)
            unit = m.group(2)
            secs = {"second": 1, "sec": 1, "minute": 60, "min": 60,
                    "hour": 3600, "hr": 3600, "day": 86400}[unit] * qty
            return dt.datetime.now() + dt.timedelta(seconds=secs), m.group(0)
        m = re.search(r"(?:at\s+|for\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", t)
        if m and (m.group(2) or m.group(3) or "at" in t or "for" in t):
            h, mi = int(m.group(1)), int(m.group(2) or 0)
            ap = (m.group(3) or "").replace(".", "")
            if ap == "pm" and h < 12:
                h += 12
            if ap == "am" and h == 12:
                h = 0
            if h > 23 or mi > 59:
                return None, None
            target = dt.datetime.now().replace(hour=h, minute=mi, second=0, microsecond=0)
            if target <= dt.datetime.now():
                target += dt.timedelta(days=1)
            return target, target.strftime("%I:%M %p")
        return None, None

    def add_item(self, kind, label, when_text):
        when, _ = self.parse_when(when_text)
        if not when:
            return "I couldn't understand the time. Try 'in 10 minutes' or 'at 6:30 pm'."
        with self.lock:
            item = {"id": self.next_id, "kind": kind, "label": label, "when": when}
            self.next_id += 1
            self.items.append(item)
        self.notify("refresh", None)
        stamp = when.strftime("%I:%M %p, %d %b")
        if kind == "alarm":
            return f"Alarm #{item['id']} set for {stamp}."
        return f"Okay, I'll remind you to {label} at {stamp} (reminder #{item['id']})."

    def list_items(self):
        with self.lock:
            items = sorted(self.items, key=lambda i: i["when"])
        if not items:
            return "You have no active reminders or alarms."
        return "Active items:\n" + "\n".join(
            f"#{i['id']} [{i['kind']}] {i['label']} - {i['when'].strftime('%I:%M %p, %d %b')}"
            for i in items)

    def cancel_items(self, arg):
        arg = arg.strip().lower()
        with self.lock:
            if arg in ("", "all"):
                n = len(self.items)
                self.items.clear()
            else:
                num = re.sub(r"\D", "", arg)
                before = len(self.items)
                self.items = [i for i in self.items if str(i["id"]) != num]
                n = before - len(self.items)
        self.notify("refresh", None)
        return f"Cancelled {n} item(s)." if n else "I couldn't find that one."

    def due_items(self):
        now, due = dt.datetime.now(), []
        with self.lock:
            for i in list(self.items):
                if i["when"] <= now:
                    due.append(i)
                    self.items.remove(i)
        return due

    # ---------- volume ----------
    def _get_volume(self):
        try:
            if OS == "Darwin":
                out = subprocess.check_output(
                    ["osascript", "-e", "output volume of (get volume settings)"]).decode()
                return int(out.strip())
            if OS == "Linux":
                out = subprocess.check_output(["amixer", "get", "Master"]).decode()
                return int(re.search(r"\[(\d+)%\]", out).group(1))
            if OS == "Windows":
                from pycaw.pycaw import AudioUtilities
                return round(AudioUtilities.GetSpeakers().EndpointVolume
                             .GetMasterVolumeLevelScalar() * 100)
        except Exception:
            pass
        return None

    def _set_volume(self, pct):
        pct = max(0, min(100, int(pct)))
        if OS == "Darwin":
            subprocess.run(["osascript", "-e", f"set volume output volume {pct}"], check=True)
        elif OS == "Linux":
            subprocess.run(["amixer", "-q", "sset", "Master", f"{pct}%"], check=True)
        elif OS == "Windows":
            from pycaw.pycaw import AudioUtilities
            AudioUtilities.GetSpeakers().EndpointVolume.SetMasterVolumeLevelScalar(pct / 100, None)
        else:
            raise RuntimeError("Unsupported OS")
        return pct

    def volume(self, text):
        t = text.lower()
        try:
            if "unmute" in t:
                return f"Unmuted. Volume {self._set_volume(self._get_volume() or 50)}%."
            if "mute" in t:
                self._set_volume(0)
                return "Muted."
            m = re.search(r"(\d{1,3})", t)
            if m:
                return f"Volume set to {self._set_volume(int(m.group(1)))}%."
            cur = self._get_volume()
            if any(w in t for w in ("up", "increase", "louder", "raise")):
                return f"Volume up to {self._set_volume((cur or 50) + 10)}%."
            if any(w in t for w in ("down", "decrease", "lower", "quieter", "reduce")):
                return f"Volume down to {self._set_volume((cur or 50) - 10)}%."
            if "max" in t or "full" in t:
                return f"Volume set to {self._set_volume(100)}%."
            return f"Current volume is {cur}%." if cur is not None else "I couldn't read the volume."
        except ImportError:
            return "On Windows, volume control needs: pip install pycaw comtypes"
        except Exception as e:
            return f"I couldn't change the volume ({e.__class__.__name__})."

    # ---------- files ----------
    def find_files(self, name):
        name = name.strip(" \"'").lower()
        if not name:
            return "What file name should I look for?"
        skip = {"node_modules", "__pycache__", "site-packages", "AppData", "Library", ".git"}
        found, start = [], time.time()
        for root, dirs, files in os.walk(os.path.expanduser("~")):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in skip]
            for f in files:
                if name in f.lower():
                    found.append(os.path.join(root, f))
            if len(found) >= 15 or time.time() - start > 25:
                break
        self.last_files = found
        if not found:
            return f"No files matching '{name}' in your home folder."
        return ("Found these files (say 'open file 1' to open one):\n"
                + "\n".join(f"{n}. {p}" for n, p in enumerate(found, 1)))

    def open_file(self, num):
        try:
            path = self.last_files[int(num) - 1]
        except (ValueError, IndexError):
            return "Search for a file first, then say 'open file 1'."
        try:
            if OS == "Windows":
                os.startfile(path)  # type: ignore[attr-defined]
            elif OS == "Darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
            return f"Opening {os.path.basename(path)}."
        except Exception as e:
            return f"I couldn't open that file ({e.__class__.__name__})."


# ----------------------------------------------------------------------------
# Natural-language command router
# ----------------------------------------------------------------------------
class Router:
    """Maps free-form text to skills with lightweight intent patterns."""

    def __init__(self, skills):
        self.s = skills

    def intent(self, text):
        """Return a zero-arg callable for the text, or None if not understood."""
        t = text.strip()
        low = t.lower().strip(" .!?")
        s = self.s

        if re.fullmatch(r"(hi|hello|hey|good (morning|afternoon|evening))( nova)?", low):
            h = dt.datetime.now().hour
            g = "Good morning" if h < 12 else "Good afternoon" if h < 17 else "Good evening"
            return lambda: f"{g}! How can I help?"
        if re.search(r"\b(thanks|thank you)\b", low):
            return lambda: "You're welcome!"
        if low in ("help", "what can you do", "commands"):
            return lambda: HELP_TEXT
        if re.search(r"\b(what('s| is) the )?(time|date|day)\b", low) and len(low.split()) <= 6:
            return s.now

        m = re.match(r"(?:cancel|delete|remove|clear)\s+(?:all\s+)?(?:reminder|alarm)s?\s*#?(\d*|all)?", low)
        if m:
            arg = m.group(1) or ("all" if "all" in low else "")
            return lambda: s.cancel_items(arg)
        if re.search(r"(list|show|what are|my)\s.*(reminder|alarm)s?", low) or low in ("reminders", "alarms"):
            return s.list_items

        m = re.match(r"(?:set|create|add|wake me)\s*(?:up\s*)?(?:an?\s+)?alarm\s*(.*)", low)
        if m:
            when = m.group(1)
            return lambda: s.add_item("alarm", "Alarm", when)

        m = re.match(r"remind me\s+(in .+?)\s+(?:to|about)\s+(.+)", low)  # remind me in 5 min to X
        if m:
            when, label = m.group(1), m.group(2)
            return lambda: s.add_item("reminder", label, when)
        m = re.match(r"remind me\s+(?:to|about)\s+(.+?)\s+((?:in|at)\s+.+)", low)  # remind me to X in 5 min
        if m:
            label, when = m.group(1), m.group(2)
            return lambda: s.add_item("reminder", label, when)
        if low.startswith("remind"):
            return lambda: "Try: 'remind me to call mom in 15 minutes' or 'remind me to stretch at 5 pm'."

        if re.search(r"\b(volume|mute|unmute|louder|quieter)\b", low):
            return lambda: s.volume(low)

        m = re.match(r"open file\s*#?(\d+)", low)
        if m:
            return lambda: s.open_file(m.group(1))
        m = re.match(r"(?:find|search|locate|look for)\s+(?:the\s+)?(?:files?|documents?)\s*(?:named|called)?\s*(.+)", low)
        if m:
            return lambda: s.find_files(m.group(1))

        if re.search(r"\b(weather|temperature|forecast)\b", low):
            m = re.search(r"\b(?:in|for|at|of)\s+([a-z .,'-]+?)(?:\s+(?:today|now|tomorrow))?$", low)
            city = m.group(1) if m else ""
            return lambda: s.weather(city)
        if re.search(r"\b(news|headlines)\b", low):
            m = re.search(r"\b(?:about|on|for|regarding)\s+(.+)", low)
            topic = m.group(1) if m else ""
            return lambda: s.news(topic)

        m = (re.match(r"(?:search\s+)?(?:wikipedia|wiki)(?:\s+(?:for|about))?\s+(.+)", low)
             or re.match(r"(?:who is|who was|who are|what is|what are|what was|tell me about|explain|define)\s+(.+)", low))
        if m:
            return lambda: s.wiki(m.group(1))
        return None

    def plan(self, text):
        """Split compound requests ('X and then Y') into runnable steps."""
        parts = [p for p in re.split(r"\s*(?:;|\band then\b|\bthen\b|\balso\b)\s*", text) if p.strip()]
        expanded = []
        for p in parts:
            sub = [x for x in re.split(r"\s+and\s+", p) if x.strip()]
            if len(sub) > 1 and all(self.intent(x) for x in sub):
                expanded += sub
            else:
                expanded.append(p)
        return expanded


HELP_TEXT = (
    "Here's what I can do:\n"
    "• Weather: 'weather in London'\n"
    "• Wikipedia: 'who is Marie Curie', 'wikipedia machine learning'\n"
    "• News: 'news' or 'news about space'\n"
    "• Reminders: 'remind me to drink water in 20 minutes'\n"
    "• Alarms: 'set alarm for 6:30 am'  |  'list reminders'  |  'cancel all reminders'\n"
    "• Volume: 'volume 40', 'volume up', 'mute', 'unmute'\n"
    "• Files: 'find file invoice', then 'open file 1'\n"
    "• Combine: 'weather in Mumbai and then news about cricket'"
)


# ----------------------------------------------------------------------------
# GUI
# ----------------------------------------------------------------------------
class App(tk.Tk):
    BG, PANEL, FG, ACCENT = "#14161c", "#1d2029", "#e6e8ee", "#6c8cff"

    def __init__(self):
        super().__init__()
        self.title("Nova - Virtual Assistant")
        self.geometry("920x620")
        self.minsize(760, 480)
        self.configure(bg=self.BG)

        self.q = queue.Queue()
        self.skills = Skills(lambda kind, payload: self.q.put((kind, payload)))
        self.router = Router(self.skills)
        self.history, self.hist_idx = [], 0

        self.speak_var = tk.BooleanVar(value=False)
        self.tts = None
        self._build_ui()
        self.say("Hi, I'm Nova. Type 'help' to see what I can do.", speak=False)
        self.after(150, self._pump)
        self.after(1000, self._tick)

    # ----- UI -----
    def _build_ui(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=self.BG)
        style.configure("Panel.TFrame", background=self.PANEL)
        style.configure("TLabel", background=self.PANEL, foreground=self.FG)
        style.configure("TCheckbutton", background=self.PANEL, foreground=self.FG)
        style.configure("Chip.TButton", padding=6)
        style.configure("Send.TButton", padding=8, background=self.ACCENT, foreground="white")

        side = ttk.Frame(self, style="Panel.TFrame", padding=12)
        side.pack(side="right", fill="y")
        ttk.Label(side, text="Quick actions", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 6))
        for label, cmd in [("Weather", "weather"), ("Headlines", "news"), ("Time", "time"),
                           ("Reminders", "list reminders"), ("Help", "help")]:
            ttk.Button(side, text=label, style="Chip.TButton",
                       command=lambda c=cmd: self.submit(c)).pack(fill="x", pady=2)
        ttk.Separator(side).pack(fill="x", pady=10)
        ttk.Label(side, text="Reminders & alarms", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.listbox = tk.Listbox(side, width=30, height=10, bg=self.BG, fg=self.FG,
                                  relief="flat", highlightthickness=0, selectbackground=self.ACCENT)
        self.listbox.pack(fill="both", expand=True, pady=6)
        ttk.Checkbutton(side, text="Speak replies", variable=self.speak_var).pack(anchor="w")

        main = ttk.Frame(self, padding=12)
        main.pack(side="left", fill="both", expand=True)
        self.chat = tk.Text(main, wrap="word", state="disabled", bg=self.BG, fg=self.FG,
                            relief="flat", font=("Segoe UI", 11), padx=8, pady=8,
                            insertbackground=self.FG, highlightthickness=0)
        sb = ttk.Scrollbar(main, command=self.chat.yview)
        self.chat.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.chat.pack(fill="both", expand=True)
        self.chat.tag_config("you", foreground="#9db4ff", font=("Segoe UI", 11, "bold"))
        self.chat.tag_config("bot", foreground=self.FG, spacing3=8)
        self.chat.tag_config("alert", foreground="#ffb86c", font=("Segoe UI", 11, "bold"))

        row = ttk.Frame(main)
        row.pack(fill="x", pady=(10, 0))
        self.entry = tk.Entry(row, font=("Segoe UI", 12), bg=self.PANEL, fg=self.FG,
                              insertbackground=self.FG, relief="flat")
        self.entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 8))
        self.entry.bind("<Return>", lambda e: self.submit())
        self.entry.bind("<Up>", lambda e: self._history(-1))
        self.entry.bind("<Down>", lambda e: self._history(1))
        self.entry.focus_set()
        ttk.Button(row, text="Send", style="Send.TButton", command=self.submit).pack(side="right")

    def _append(self, who, text, tag):
        self.chat.configure(state="normal")
        self.chat.insert("end", f"{who}  ", tag if tag != "bot" else "you")
        self.chat.insert("end", text + "\n", tag if tag == "alert" else "bot")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def say(self, text, tag="bot", speak=True):
        self._append("Nova:", text, tag)
        if speak and self.speak_var.get() and pyttsx3:
            threading.Thread(target=self._speak, args=(text,), daemon=True).start()

    def _speak(self, text):
        try:
            engine = pyttsx3.init()
            engine.say(text.split("\n")[0][:300])
            engine.runAndWait()
        except Exception:
            pass

    def _history(self, step):
        if not self.history:
            return
        self.hist_idx = max(0, min(len(self.history), self.hist_idx + step))
        self.entry.delete(0, "end")
        if self.hist_idx < len(self.history):
            self.entry.insert(0, self.history[self.hist_idx])

    # ----- command handling -----
    def submit(self, text=None):
        text = (text or self.entry.get()).strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self.history.append(text)
        self.hist_idx = len(self.history)
        self._append("You:", text, "you")
        if text.lower() in ("exit", "quit", "bye", "goodbye"):
            self.say("Goodbye!")
            self.after(700, self.destroy)
            return
        if text.lower() in ("clear", "cls"):
            self.chat.configure(state="normal")
            self.chat.delete("1.0", "end")
            self.chat.configure(state="disabled")
            return
        threading.Thread(target=self._work, args=(text,), daemon=True).start()

    def _work(self, text):
        """Runs in a worker thread so network calls never freeze the window."""
        steps = self.router.plan(text)
        unknown = []
        for step in steps:
            fn = self.router.intent(step)
            if fn is None:
                unknown.append(step)
                continue
            try:
                self.q.put(("say", fn()))
            except Exception as e:
                self.q.put(("say", f"Something went wrong: {e}"))
        if unknown:
            self.q.put(("say", "Sorry, I didn't understand: " + "; ".join(unknown)
                        + "\nType 'help' for examples."))

    # ----- background loop -----
    def _pump(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "say":
                    self.say(payload)
                elif kind == "refresh":
                    self._refresh_list()
        except queue.Empty:
            pass
        self.after(150, self._pump)

    def _refresh_list(self):
        self.listbox.delete(0, "end")
        with self.skills.lock:
            for i in sorted(self.skills.items, key=lambda x: x["when"]):
                icon = "⏰" if i["kind"] == "alarm" else "🔔"
                self.listbox.insert("end", f"{icon} {i['when'].strftime('%I:%M %p')} {i['label'][:18]}")

    def _tick(self):
        for item in self.skills.due_items():
            msg = ("Alarm! Time to wake up / get going." if item["kind"] == "alarm"
                   else f"Reminder: {item['label']}")
            self.say(msg, tag="alert")
            self._refresh_list()
            self.bell()
            self.lift()
            self.attributes("-topmost", True)
            self.after(2500, lambda: self.attributes("-topmost", False))
            self.after(50, lambda m=msg: messagebox.showinfo("Nova", m, parent=self))
            for k in range(1, 4):
                self.after(k * 500, self.bell)
        self.after(1000, self._tick)


if __name__ == "__main__":
    if wikipedia is None:
        print("Tip: install the Wikipedia package with:  pip install wikipedia")
    App().mainloop()
