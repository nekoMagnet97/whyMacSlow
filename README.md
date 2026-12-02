# Why Mac Slow

Run this on macOS with Python 3.10 or newer. No Python packages are required.

```sh
python3 app.py
```

The app opens at [127.0.0.1:8765](http://127.0.0.1:8765). Click **Why is my Mac slow?** to capture activity, see a diagnosis, and ask follow-up questions. Press Ctrl+C in the terminal to stop. Use `--no-open` to skip opening a browser or `--port 0` to take an available port.

## GPT diagnosis

Create an [OpenAI API key](https://platform.openai.com/api-keys). If you don't already have `local_secrets.py`, copy the tracked example first.

```sh
cp local_secrets.example.py local_secrets.py
```

Set `OPENAI_API_KEY` in `local_secrets.py`, then run `python3 app.py`. Git ignores this file. The app also accepts the `OPENAI_API_KEY` environment variable if the file's key is blank or missing.

The app defaults to GPT-5 mini. Set `OPENAI_MODEL` to use another compatible model. API usage is billed by OpenAI. If GPT fails, the diagnosis shows the measured summary and the API failure. Follow-up chat shows why GPT could not answer and still offers measured quit guidance for quit questions.

With GPT enabled, diagnosis requests send scan metrics, process and app names, and recent event counts to the [OpenAI Responses API](https://developers.openai.com/api/docs/quickstart). Follow-ups also send the question and recent chat history. Process IDs and event timestamps stay local. The app sets `store: false` on requests. Confidence is the model’s subjective estimate.

## What the scan measures

- System CPU across all cores and process CPU across a roughly three-second sample. Process CPU is relative to one core.
- Estimated active, wired and compressed memory, plus resident memory for individual processes. Browser totals sum resident memory across app helpers and may count shared pages multiple times.
- Startup volume free space, primary disk throughput where available, and Wi-Fi/Ethernet traffic. Activity rates measure transfer volume.
- Recent matching unified log events for memory pressure, thermals, and storage I/O errors. Only categories, timestamps and counts are retained.
- Browser process counts and memory for common browsers. A short snapshot cannot show how long an earlier spike lasted, and the app does not read individual tabs or URLs.

The server binds to loopback and keeps a bounded set of scans in memory. Quit suggestions are advisory. The app never signals a process.
