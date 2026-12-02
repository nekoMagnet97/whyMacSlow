"""Read-only macOS sampling. All memory and storage quantities are bytes."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import os
import re
import shutil
import subprocess
import time

SAMPLE_SECONDS = 3
BROWSERS = {"google chrome", "safari", "firefox", "arc", "brave browser",
            "microsoft edge", "vivaldi", "opera", "chromium", "zen"}
EVENTS = {
    "Memory pressure": 'eventMessage CONTAINS[c] "memorystatus" OR eventMessage CONTAINS[c] "memory pressure"',
    "Thermal activity": 'subsystem BEGINSWITH "com.apple.thermal" OR eventMessage CONTAINS[c] "thermal pressure"',
    "Storage I/O errors": 'eventMessage CONTAINS[c] "I/O error" AND (process == "kernel" OR process == "diskarbitrationd")',
}


def command(*args, timeout=8):
    try:
        result = subprocess.run(args, capture_output=True, text=True, errors="replace",
                                timeout=timeout, env={**os.environ, "LC_ALL": "C"})
        return result.stdout if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def processes():
    return command("/bin/ps", "-axww", "-o", "pid=,uid=,lstart=,rss=,time=,comm=")


def parse_processes(output):
    rows = {}
    for line in output.splitlines():
        fields = line.split(None, 9)
        if len(fields) != 10:
            continue
        pid, uid, *rest = fields
        *started, rss, cpu_time, path = rest
        try:
            seconds = 0
            for part in cpu_time.split(":"):
                seconds = seconds * 60 + float(part)
            rows[int(pid)] = (int(uid), " ".join(started), int(rss) * 1024, seconds, path)
        except ValueError:
            continue
    return rows


def process_delta(before, after, seconds):
    previous = parse_processes(before)
    rows = []
    for pid, (uid, started, rss, cpu_time, path) in parse_processes(after).items():
        old = previous.get(pid)
        cpu = None
        if old and (uid, started, path) == (old[0], old[1], old[4]) and cpu_time >= old[3]:
            cpu = round((cpu_time - old[3]) * 100 / seconds, 1)
        rows.append({"pid": pid, "uid": uid, "path": path, "cpu": cpu, "rss": rss})
    return rows


def bundle(path):
    match = re.search(r"(?:^|/)([^/]+)\.app(?:/|$)", path, re.IGNORECASE)
    return match.group(1) if match else None


def app_groups(rows, owner):
    groups = {}
    for row in rows:
        name = bundle(row["path"])
        if not name or row["uid"] != owner:
            continue
        group = groups.setdefault(name, {"name": name, "rss": 0, "cpu": None,
                                        "count": 0, "browser": name.lower() in BROWSERS})
        group["rss"] += row["rss"]
        if row["cpu"] is not None:
            group["cpu"] = (group["cpu"] or 0) + row["cpu"]
        group["count"] += 1
    for group in groups.values():
        if group["cpu"] is not None:
            group["cpu"] = round(group["cpu"], 1)
    return sorted(groups.values(), key=lambda row: row["rss"], reverse=True)


def network_counters(output):
    counters = {}
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < 10 or not re.fullmatch(r"en\d+\*?", fields[0]) or not fields[2].startswith("<Link#"):
            continue
        try:
            counters[fields[0].rstrip("*")] = (int(fields[-5]), int(fields[-2]))
        except ValueError:
            continue
    return counters


def paired(read):
    start = time.monotonic()
    before = read()
    time.sleep(SAMPLE_SECONDS)
    seconds = time.monotonic() - start
    return before, read(), seconds


def network():
    def read():
        return network_counters(command("/usr/sbin/netstat", "-ibn"))
    before, after, interval = paired(read)
    rates = []
    for interface in sorted(before.keys() & after.keys()):
        rx = after[interface][0] - before[interface][0]
        tx = after[interface][1] - before[interface][1]
        if min(rx, tx) >= 0:
            rates.append({"interface": interface, "rx": round(rx / interval), "tx": round(tx / interval)})
    return rates


def cpu_usage():
    output = command("/usr/bin/top", "-l", "2", "-s", str(SAMPLE_SECONDS), "-n", "0")
    idle = re.findall(r"([\d.]+)% idle", output)
    return round(100 - float(idle[-1]), 1) if len(idle) >= 2 else None


def memory():
    output = command("/usr/bin/vm_stat")
    size = re.search(r"page size of (\d+)", output)
    pages = dict(re.findall(r"^([^:]+):\s+(\d+)\.", output, re.M))
    total = command("/usr/sbin/sysctl", "-n", "hw.memsize").strip()
    active_keys = ("Pages active", "Pages wired down", "Pages occupied by compressor")
    used = sum(int(pages[key]) for key in active_keys) * int(size[1]) if size and all(key in pages for key in active_keys) else None
    pressure = re.search(r"memory free percentage:\s*(\d+)%", command("/usr/bin/memory_pressure", "-Q"))
    return {"active": used, "total": int(total) if total.isdigit() else None,
            "availableIndicator": int(pressure[1]) if pressure else None}


def disk_activity(device):
    if not device:
        return None
    # APFS data volumes usually sit on a synthesized disk. Resolve its
    # physical stores so external drives don't inflate startup-disk activity.
    import plistlib
    info = command("/usr/sbin/diskutil", "info", "-plist", device)
    try:
        stores = plistlib.loads(info.encode()).get("APFSPhysicalStores", [])
        drives = list(dict.fromkeys(re.sub(r"s\d+.*$", "", store) for store in stores if isinstance(store, str)))
    except (ValueError, TypeError, AttributeError, plistlib.InvalidFileException):
        drives = []
    if not drives:
        # Resolve an APFS container through the topology when info omits stores.
        listing = command("/usr/sbin/diskutil", "apfs", "list")
        physical = []
        for line in listing.splitlines():
            container = re.search(r"Container (disk\d+)", line)
            if container:
                physical = []
            store = re.search(r"Physical Store (disk\d+)s\d+", line)
            if store:
                physical.append(store[1])
            if re.search(r"Volume " + re.escape(device) + r"\b", line):
                drives = list(dict.fromkeys(physical))
                break
    if not drives:
        return None
    output = command("/usr/sbin/iostat", "-d", "-w", str(SAMPLE_SECONDS), "-c", "2", *drives)
    samples = [line.split() for line in output.splitlines() if re.fullmatch(r"[\d.\s]+", line) and line.strip()]
    if len(samples) < 2 or len(samples[-1]) != len(drives) * 3:
        return None
    try:
        return round(sum(float(rate) for rate in samples[-1][2::3]), 2)
    except ValueError:
        return None


def storage():
    volume = "/System/Volumes/Data" if Path("/System/Volumes/Data").is_dir() else "/"
    usage = shutil.disk_usage(volume)
    output = command("/bin/df", "-k", volume).splitlines()
    device = re.search(r"^/dev/(disk\S+)", output[-1]) if output else None
    return {"free": usage.free, "total": usage.total,
            "mbps": disk_activity(device[1] if device else None)}


def events():
    predicate = " OR ".join(f"({value})" for value in EVENTS.values())
    output = command("/usr/bin/log", "show", "--last", "30m", "--style", "compact",
                     "--predicate", predicate, timeout=10)
    if not output.strip():
        return None
    counts = dict.fromkeys(EVENTS, 0)
    recent = []
    for line in output.splitlines():
        match = re.match(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", line)
        if not match:
            continue
        lower = line.lower()
        categories = []
        if "memorystatus" in lower or "memory pressure" in lower:
            categories.append("Memory pressure")
        if "thermal" in lower:
            categories.append("Thermal activity")
        if "i/o error" in lower:
            categories.append("Storage I/O errors")
        for category in categories:
            counts[category] += 1
            recent.append({"time": match[1], "category": category})
    return {"counts": counts, "recent": recent[-8:][::-1]}


def collect():
    with ThreadPoolExecutor(max_workers=6) as pool:
        cpu = pool.submit(cpu_usage)
        ram = pool.submit(memory)
        disk = pool.submit(storage)
        net = pool.submit(network)
        logs = pool.submit(events)
        before, after, seconds = paired(processes)
    rows = process_delta(before, after, seconds)
    apps = app_groups(rows, os.getuid())
    by_cpu = sorted(rows, key=lambda row: row["cpu"] or 0, reverse=True)[:8]
    by_ram = sorted(rows, key=lambda row: row["rss"], reverse=True)[:8]
    top = {row["pid"]: row for row in by_cpu + by_ram}
    return {
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sampleSeconds": round(seconds, 1), "cpu": cpu.result(), "memory": ram.result(),
        "disk": disk.result(), "network": net.result(), "events": logs.result(),
        "processCount": len(rows) if after else None,
        "processes": [{"pid": row["pid"], "name": Path(row["path"]).name,
                       "cpu": row["cpu"], "rss": row["rss"],
                       "app": bundle(row["path"]), "owned": row["uid"] == os.getuid()}
                      for row in top.values()],
        "apps": apps[:12], "browsers": [app for app in apps if app["browser"]],
    }
