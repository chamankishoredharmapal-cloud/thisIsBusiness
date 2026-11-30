"""Step 5: prove Ollama + Qwen3-4B alone (no Pipecat). Cold load, first token, generation speed, RAM/CPU,
network connections of the Ollama processes, and system responsiveness (timer jitter while inferring)."""
from __future__ import annotations

import json
import statistics
import subprocess
import threading
import time
import urllib.request

import psutil

URL = "http://127.0.0.1:11434"
MODEL = "qwen3-4b-vyapar"


def ollama_procs():
    return [p for p in psutil.process_iter(["name", "pid"]) if (p.info["name"] or "").lower() in
            ("ollama.exe", "llama-server.exe")]


class Mon(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.s, self.stop, self.conns, self.jitter = [], False, set(), []
        psutil.cpu_percent(None)

    def run(self):
        while not self.stop:
            t = time.perf_counter()
            time.sleep(0.05)
            self.jitter.append((time.perf_counter() - t - 0.05) * 1000)    # responsiveness probe
            if len(self.jitter) % 5 == 0:
                rss = cpu_p = 0
                for p in ollama_procs():
                    try:
                        rss += p.memory_info().rss
                        for c in p.net_connections(kind="inet"):
                            if c.raddr:
                                self.conns.add(f"{p.info['name']} -> {c.raddr.ip}:{c.raddr.port}")
                    except psutil.Error:
                        pass
                vm = psutil.virtual_memory()
                self.s.append({"rss_mb": rss // 2 ** 20, "sys_avail_mb": vm.available // 2 ** 20,
                               "cpu": psutil.cpu_percent(None)})


def post(path, body, stream=False):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=600)


def generate(prompt, label):
    t0 = time.perf_counter()
    first = None
    final = None
    text = []
    with post("/api/generate", {"model": MODEL, "prompt": prompt, "stream": True,
                                "options": {"num_predict": 120}}) as r:
        for line in r:
            d = json.loads(line)
            if d.get("response") and first is None:
                first = time.perf_counter() - t0
            text.append(d.get("response", ""))
            if d.get("done"):
                final = d
    ns = 1e9
    out = {"label": label, "wall_s": round(time.perf_counter() - t0, 2), "first_token_s": round(first, 2),
           "load_s": round(final["load_duration"] / ns, 2),
           "prompt_tokens": final.get("prompt_eval_count"), "prompt_s": round(final.get("prompt_eval_duration", 0) / ns, 2),
           "prompt_tok_s": round(final.get("prompt_eval_count", 0) / max(final.get("prompt_eval_duration", 1) / ns, 1e-9), 1),
           "gen_tokens": final["eval_count"], "gen_tok_s": round(final["eval_count"] / (final["eval_duration"] / ns), 2),
           "reply": "".join(text).strip()[:160]}
    print(json.dumps(out))
    return out


if __name__ == "__main__":
    # unload first so the first call measures a cold load from disk
    try:
        post("/api/generate", {"model": MODEL, "keep_alive": 0}).read()
    except Exception:
        pass
    time.sleep(2)
    base_avail = psutil.virtual_memory().available // 2 ** 20
    m = Mon()
    m.start()
    res = [generate("In one sentence, what is a GST invoice?", "cold")]
    long = ("You are a billing assistant. " * 40) + "\nList three textile items a shop might sell, comma separated."
    res.append(generate(long, "warm, ~400-token prompt"))
    res.append(generate("Say 'Done.' and nothing else.", "warm, tiny"))
    m.stop = True
    time.sleep(0.3)
    ps = subprocess.run([r"E:\vyaparDOC\poc\ollama\ollama.exe", "ps"], capture_output=True, text=True,
                        env={**__import__("os").environ, "OLLAMA_HOST": "127.0.0.1:11434"}).stdout
    j = sorted(m.jitter)
    summary = {"ollama_ps": ps.strip(), "peak_ollama_rss_mb": max(x["rss_mb"] for x in m.s),
               "sys_avail_before_mb": base_avail, "min_sys_avail_mb": min(x["sys_avail_mb"] for x in m.s),
               "mean_cpu_during": round(statistics.mean(x["cpu"] for x in m.s), 1),
               "max_cpu_during": max(x["cpu"] for x in m.s),
               "timer_jitter_ms_p50_p99_max": [round(j[len(j) // 2], 1), round(j[int(len(j) * 0.99) - 1], 1), round(j[-1], 1)],
               "ollama_remote_connections": sorted(m.conns)}
    print(json.dumps(summary, indent=1))
    json.dump({"runs": res, "summary": summary}, open(r"E:\vyaparDOC\poc\logs\ollama_selftest.json", "w"), indent=1)
