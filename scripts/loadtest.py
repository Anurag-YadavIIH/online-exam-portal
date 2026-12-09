#!/usr/bin/env python3
# Usage: python scripts/loadtest.py <participants> <autosave_seconds> <answer_phase_seconds> <server_pid>
# Needs: pip install httpx; a running server with the exam named by LOADTEST_EXAM (default "sample-ambedkar-quiz") opened by an admin.
"""Simulate N phones: register, start the exam, answer with autosaves, then all submit together."""
import asyncio, os, random, statistics, sys, time
import httpx
BASE = "http://127.0.0.1:8000"; N = int(sys.argv[1]); SAVE_EVERY = float(sys.argv[2]); ANSWER_PHASE = float(sys.argv[3])
PID = int(sys.argv[4]); EXAM = os.getenv("LOADTEST_EXAM", "sample-ambedkar-quiz")
lat = {}; errors = []
def cpu():  # server process CPU seconds (user+sys)
    f = open(f"/proc/{PID}/stat").read().split(); t = os.sysconf("SC_CLK_TCK"); return (int(f[13]) + int(f[14])) / t
async def call(c, kind, method, url, **kw):
    t = time.perf_counter()
    try:
        r = await c.request(method, url, **kw)
        if r.status_code >= 400: errors.append((kind, r.status_code, r.text[:120]))
        return r
    except Exception as e:
        errors.append((kind, "EXC", repr(e)[:120]))
    finally:
        lat.setdefault(kind, []).append(time.perf_counter() - t)
async def user(i, phase):
    async with httpx.AsyncClient(base_url=BASE, timeout=60) as c:
        await call(c, "register", "POST", "/api/auth/register", json={"name": f"Student {i}", "email": f"s{i}@load.test",
                   "phone": "9876543210", "qualification": "12th", "password": "secret123"})
        await phase["start"].wait()
        r = await call(c, "start", "POST", f"/api/exams/{EXAM}/start")
        aid = r.json()["attempt_id"]
        d = (await call(c, "load_exam", "GET", f"/api/attempts/{aid}")).json()
        qids = [q["id"] for q in d["questions"]]; answers = {}
        t_end = time.time() + ANSWER_PHASE
        await asyncio.sleep(random.uniform(0, SAVE_EVERY))
        while time.time() < t_end:
            for _ in range(2):
                answers[random.choice(qids)] = random.randint(0, 3)
            await call(c, "autosave", "POST", f"/api/attempts/{aid}/save", json={"answers": answers, "tab_switches": 0})
            await asyncio.sleep(SAVE_EVERY * random.uniform(0.7, 1.3))
        await phase["submit"].wait()
        await call(c, "submit", "POST", f"/api/attempts/{aid}/submit", json={"answers": answers, "auto": True})
        await call(c, "result", "GET", f"/api/attempts/{aid}/result")
async def main():
    phase = {"start": asyncio.Event(), "submit": asyncio.Event()}
    marks = {}
    marks["t0"], marks["c0"] = time.time(), cpu()
    tasks = [asyncio.create_task(user(i, phase)) for i in range(N)]
    while len(lat.get("register", [])) < N: await asyncio.sleep(0.2)
    marks["t1"], marks["c1"] = time.time(), cpu(); phase["start"].set()
    await asyncio.sleep(ANSWER_PHASE + 2)
    marks["t2"], marks["c2"] = time.time(), cpu(); phase["submit"].set()
    await asyncio.gather(*tasks)
    marks["t3"], marks["c3"] = time.time(), cpu()
    # wait for background certificate + email work to finish
    await asyncio.sleep(1)
    prev = -1
    while True:
        c = cpu(); 
        if c - prev < 0.05: break
        prev = c; await asyncio.sleep(1.5)
    marks["t4"], marks["c4"] = time.time(), cpu()
    print(f"participants={N} autosave_every={SAVE_EVERY}s answer_phase={ANSWER_PHASE}s errors={len(errors)}")
    for e in errors[:8]: print("  ERR", e)
    for k, v in lat.items():
        v = sorted(v); print(f"  {k:10} n={len(v):5} p50={statistics.median(v)*1000:7.0f}ms p95={v[int(len(v)*.95)-1]*1000:7.0f}ms max={v[-1]*1000:7.0f}ms")
    for name, a, b in [("registration rush", 0, 1), ("writing (autosaves)", 1, 2), ("everyone submits", 2, 3), ("certificates+emails after", 3, 4)]:
        wall = marks[f"t{b}"] - marks[f"t{a}"]; cs = marks[f"c{b}"] - marks[f"c{a}"]
        print(f"  {name:26} wall={wall:6.1f}s  server_cpu={cs:6.1f}s  avg_cpu_use={cs/wall:5.2f} cores")
asyncio.run(main())
