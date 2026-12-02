# Why Mac Slow

Run this on macOS with Python 3.10 or newer. No Python packages are required.

```sh
python3 app.py
```

The app opens at [127.0.0.1:8765](http://127.0.0.1:8765). Click **Why is my Mac slow?** to capture activity, see a diagnosis, and ask follow-up questions. Press Ctrl+C in the terminal to stop. Use `--no-open` to skip opening a browser or `--port 0` to take an available port.

## Local AI

Install [Ollama](https://ollama.com/download/mac), start it, and download a model once.

```sh
ollama pull qwen2.5:3b
python3 app.py
```

Choose a different installed local model with `MAC_SLOW_MODEL=model:tag python3 app.py`. Scans work without Ollama and provide a measured summary and basic quit guidance. With Ollama, the app sends a compact snapshot to the loopback API and uses the local model for diagnosis and open-ended chat. A confidence percentage is the model’s subjective estimate.

## What the scan measures

- System CPU across all cores and process CPU across a roughly three-second sample. Process CPU is relative to one core.
- Estimated active, wired and compressed memory, plus resident memory for individual processes. Browser totals sum resident memory across app helpers and may count shared pages multiple times.
- Startup volume free space, primary disk throughput where available, and Wi-Fi/Ethernet traffic. Activity rates measure transfer volume.
- Recent matching unified log events for memory pressure, thermals, and storage I/O errors. Only categories, timestamps and counts are retained.
- Browser process counts and memory for common browsers. A short snapshot cannot show how long an earlier spike lasted, and the app does not read individual tabs or URLs.

The server binds to loopback and keeps a bounded set of scans in memory. Quit suggestions are advisory. The app never signals a process.
