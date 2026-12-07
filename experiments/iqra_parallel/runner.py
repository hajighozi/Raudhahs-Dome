"""Experimental parallel worker runner. No automatic publication or student data."""
import argparse, concurrent.futures, hashlib, json, os, subprocess, sys, time, urllib.request, uuid

ROLES = {
    "flora": "Develop a pedagogical scene integrating Quran, nature, Prophet, civilization, and reasoning/mathematics. Label proposals and source gaps.",
    "fauna": "Plan a 15–20 minute school concert with 14 fictional actors and practical staging transitions.",
    "forge": "Write original dialogue and song-title cues, without copyrighted lyrics. Include rehearsal tests."
}
FIXTURES = {"flora": "Five domains through questions.", "fauna": "18-minute timeline: 3+4+8+3.", "forge": "Original dialogue and IQRO finale cue."}
def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def worker(role, mode, fault):
    start = time.time()
    if fault == role:
        raise RuntimeError("injected failure")
    if mode == "fixture":
        time.sleep(0.5)
        result = FIXTURES[role]
    else:
        data = {"model": os.environ["OPENAI_MODEL"],
                "instructions": ROLES[role] + " No real student names or sensitive data. Do not invent evidence.",
                "input": "Create an independent IQRA KITA concert proposal.",
                "max_output_tokens": 1800}
        request = urllib.request.Request("https://api.openai.com/v1/responses",
            json.dumps(data).encode(), {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"], "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=65) as response:
            payload = json.load(response)
        if payload.get("status") != "completed":
            raise RuntimeError("incomplete model response")
        result = "\n".join(c["text"] for i in payload.get("output", []) for c in i.get("content", []) if c.get("type") == "output_text")
    if not result.strip():
        raise RuntimeError("empty output")
    return dict(role=role, pid=os.getpid(), start=start, end=time.time(), mode=mode, output=result, sha256=digest(result))

def run(mode, fault=""):
    if mode == "live" and not all(os.environ.get(k) for k in ("OPENAI_API_KEY", "OPENAI_MODEL")):
        raise RuntimeError("Live configuration missing; no fixture fallback")
    results, errors = {}, {}
    def launch(role):
        p = subprocess.run([sys.executable, __file__, "--mode", mode, "--worker", role, "--fault", fault],
                           capture_output=True, text=True, timeout=90, check=True)
        r = json.loads(p.stdout)
        if r["role"] != role or r["mode"] != mode or r["sha256"] != digest(r["output"]):
            raise ValueError("receipt mismatch")
        return r
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {pool.submit(launch, r): r for r in ROLES}
        for f in concurrent.futures.as_completed(jobs):
            r = jobs[f]
            try:
                results[r] = f.result()
            except Exception as e:
                errors[r] = type(e).__name__
    complete = set(results) == set(ROLES) and not errors
    overlap = bool(complete and max(r["start"] for r in results.values()) < min(r["end"] for r in results.values()))
    distinct = bool(complete and len({r["pid"] for r in results.values()}) == 3)
    status = ("FIXTURE_PASS" if mode == "fixture" else "LIVE_PENDING_REVIEW") if complete and overlap and distinct else "BLOCKED"
    return dict(run_id=uuid.uuid4().hex, mode=mode, workers=results, errors=errors,
                parallel_overlap=overlap, distinct_processes=distinct, status=status,
                auto_publish=False, human_review_required=True)

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", required=True, choices=["live", "fixture"])
    p.add_argument("--worker", choices=ROLES)
    p.add_argument("--fault", default="", choices=["", *ROLES])
    a = p.parse_args()
    result = worker(a.worker, a.mode, a.fault) if a.worker else run(a.mode, a.fault)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(1 if result.get("status") == "BLOCKED" else 0)
