# Virtual_Assistant

Nova is a lightweight desktop virtual assistant written in Python. Type natural-language commands into a clean dark-themed chat window and Nova will fetch weather, look things up on Wikipedia, read the news, set reminders and alarms, control your system volume, and find files on your computer. It can even chain several requests into one message.

Everything lives in a single file (`virtual_assistant.py`), uses the Python standard library for almost everything, and needs no API keys.

## Features

| Skill | What it does | Example commands |
|---|---|---|
| **Weather** | Live conditions and today's forecast for any city (via [Open-Meteo](https://open-meteo.com/)) | `weather in Chennai`, `forecast for London` |
| **Wikipedia** | Short summary plus a link to the full article | `who is Ada Lovelace`, `wikipedia black holes` |
| **News** | Top headlines, or headlines on a topic (via Google News RSS) | `news`, `news about cricket` |
| **Reminders** | One-off reminders with a pop-up alert | `remind me to drink water in 10 minutes` |
| **Alarms** | Alarms at a clock time | `set alarm for 6:30 am` |
| **Manage items** | List or cancel reminders and alarms | `list reminders`, `cancel all reminders`, `cancel reminder 2` |
| **Volume** | Set, raise, lower or mute system volume | `volume 40`, `volume up`, `mute`, `unmute` |
| **File search** | Search your home folder, then open a result | `find file resume`, then `open file 1` |
| **Time & date** | Current time and date | `what time is it` |
| **Task chaining** | Run several commands in one message | `weather in Delhi and then news about AI` |
| **Spoken replies** | Optional text-to-speech via a sidebar checkbox | Tick **Speak replies** |

## Requirements

- Python 3.8 or newer
- Tkinter (bundled with most Python installs; on some Linux distros install `python3-tk`)
- An internet connection for weather, Wikipedia and news

### Python packages

| Package | Needed for | Required? |
|---|---|---|
| `wikipedia` | Wikipedia lookups | Recommended |
| `pyttsx3` | Spoken replies | Optional |
| `pycaw`, `comtypes` | Exact volume control on Windows | Windows only |

### Platform notes

- **Windows:** volume control uses `pycaw`.
- **macOS:** volume control uses `osascript` (built in).
- **Linux:** volume control uses `amixer` (from ALSA utils); files open with `xdg-open`.

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/Virtual_Assistant.git
cd Virtual_Assistant

# 2. (Optional) create a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. (Optional) enable spoken replies
pip install pyttsx3
```

## Usage

```bash
python virtual_assistant.py
```

A window opens. Type a command and press **Enter** (or click **Send**).

- **↑ / ↓** cycle through your previous commands.
- The **Quick actions** sidebar has one-click shortcuts for Weather, Headlines, Time, Reminders and Help.
- Active reminders and alarms appear in the sidebar list.
- Type `help` for the full command list, `clear` to wipe the chat, and `exit` / `quit` / `bye` to close.

### Example session

```
You:  weather in Mumbai and then news about cricket
Nova: Weather in Mumbai, India: partly cloudy, 29.4°C (feels like 33.1°C). ...
Nova: Top headlines about cricket:
      1. ...

You:  remind me to stretch in 15 minutes
Nova: Okay, I'll remind you to stretch at 04:45 PM, 16 Dec (reminder #1).

You:  find file invoice
Nova: Found these files (say 'open file 1' to open one):
      1. /home/you/Documents/invoice_2026.pdf
```

When a reminder or alarm is due, Nova posts an alert in the chat, plays the system bell, brings the window to the front and shows a pop-up.

## Configuration

Change the default city used when you ask for weather without naming a place by editing this line near the top of `virtual_assistant.py`:

```python
DEFAULT_CITY = "Chennai"
```

## How it works

The code is organized into three parts:

1. **`Skills`** – the actual capabilities (weather, Wikipedia, news, reminders, volume, files). Each skill returns a plain string.
2. **`Router`** – maps free-form text to a skill using lightweight regex intent patterns, and splits compound requests (`X and then Y`) into steps.
3. **`App`** – the Tkinter GUI. Commands run in a background thread so network calls never freeze the window, and results are passed back to the UI through a thread-safe queue.

### Adding your own skill

1. Add a method to `Skills` that returns a string.
2. Add a matching pattern in `Router.intent()` that returns a zero-argument callable.
3. Add a line to `HELP_TEXT` so users can discover it.

## Limitations

- Reminders and alarms are stored in memory only, so they are lost when the app closes.
- Command understanding is pattern-based, not a language model, so phrasing outside the supported patterns may not be recognized (type `help` for examples).
- File search scans your home folder only and stops after 15 matches or about 25 seconds.
- Alarms and reminders are set for today or, if the time has already passed, tomorrow.

## Project structure

```
Virtual_Assistant/
├── virtual_assistant.py   # The entire application
├── requirements.txt       # Python dependencies
├── LICENSE                # MIT License
├── .gitignore
└── README.md
```

## License

Released under the [MIT License](LICENSE).
