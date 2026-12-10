# -*- coding: utf-8 -*-
"""LLM 独立视图实验：测试真正多样的生成源能否突破"同源投票+0.3%"天花板。

用 relay 的 claude/gemini 做独立 drafter（与确定性 subject_drafter 完全不同源），
再对同一组块做共识选优，量测 verifier 质量分增益。
"""
import sys, os, json, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scoreir import work_plan as W, gen_orch as G, verifier as V, subject as S, adapters as AD

RELAY = "https://api.relayrouter.app/v1/chat/completions"
KEYS = [
    "sk-DWGmDjfVo82ZkQCUqDNFT8sGptwmn4EUDGZhZ0VSU4JRSX30",
    "sk-9ODup2TGmMq3jFkPZPvA0e4BcNlIyTq6WdXsRjF0KbVnHmEa",
]
MODELS = ["claude-sonnet-4-6", "gemini-3.1-pro-preview"]

def llm_draft(prompt, model, key_idx=0):
    """Call relay for one melodic draft attempt."""
    data = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 512, "temperature": 0.8,
    }).encode()
    req = urllib.request.Request(RELAY, data=data,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {KEYS[key_idx % len(KEYS)]}"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                resp = json.loads(r.read())
                return resp["choices"][0]["message"]["content"]
        except Exception:
            time.sleep(5 * (attempt + 1))
    return None

def parse_notes(text, key_name):
    """Extract valid pitches from LLM output (accept any A-G, no scale filter)."""
    import re
    notes = re.findall(r'\b([A-G][#b]?)(\d)\b', text)
    return [f"{n}{o}" for n, o in notes[:16]]

def _name_midi(n):
    from scoreir import instruments as I
    return I.name_to_midi(n)

def make_prompt(block, part, grid_str):
    """Prompt mimicking the drafter's task, giving LLM full creative freedom."""
    return f"""You are an orchestral composer. Write a {block.time} melody for {part.instrument} 
in {block.key} (Chinese pentatonic gong/shang/jue/zhi/yu mode). 
Section: {block.section}. Bars: {block.bars}. 
Use note names like D4, E4, F#4, A4, B4 (octave 1-7). 
Output ONLY a sequence of notes separated by spaces, max 4 bars.
For a military/triumphant Chinese style, prefer ascending contours and strong downbeats."""

def run_experiment(n_blocks=10):
    plan = W.build_plan(form_spec="symphony-guofeng", total_bars=400)
    blocks = [b for b in plan.blocks if b.movement in (0, 3)][:n_blocks]
    part = plan.parts[0]

    results = []
    for blk in blocks:
        # deterministic view: build grid + draft + conform using same pattern as compose.py
        dens = getattr(plan, "densities", {})
        g = G.grid_for(blk.time, dens.get(blk.index, blk.texture or "normal"))
        det_draft = S.subject_drafter(blk, part, g)
        det_conf = G.conform(det_draft, g, blk.bars, part.id)

        # LLM views (truly independent source)
        llm_views = []
        for mi, model in enumerate(MODELS):
            prompt = make_prompt(blk, part, "")
            raw = llm_draft(prompt, model, mi)
            if raw:
                notes = parse_notes(raw, blk.key)
                if notes:
                    llm_views.append(" ".join(notes) + " d=0.25")
            time.sleep(1)

        if not llm_views:
            continue

        # score each with verifier
        scores = []
        for ev in [det_conf] + llm_views:
            f = V.block_features(ev, blk.key, (36, 96))
            scores.append(V.quality(f, lead=True))

        best_idx = max(range(len(scores)), key=lambda i: scores[i])
        results.append({
            "section": blk.section, "det": scores[0],
            "llm_best": max(scores[1:]), "best": scores[best_idx],
            "improved": best_idx > 0,
            "correlation": abs(scores[0] - max(scores[1:])) / max(0.01, scores[0]),
        })

    if not results:
        return {"error": "no valid LLM responses (all failed)"}

    det_avg = sum(r["det"] for r in results) / len(results)
    cons_avg = sum(r["best"] for r in results) / len(results)
    improves = sum(1 for r in results if r["improved"])
    n = len(results)
    gain = (cons_avg - det_avg) / max(0.01, det_avg) * 100
    return {
        "n": n, "det_avg": round(det_avg, 4),
        "consensus_avg": round(cons_avg, 4),
        "gain_pct": round(gain, 1),
        "improves": improves, "ties_or_worse": n - improves,
        "conclusion": ("INDEPENDENT VIEWS BREAK CEILING (>+0.3%)" if gain > 5 else
                      "Even LLM views show limited gain (+{:.1f}%) — verifier may "
                      "underweight novelty vs. correctness".format(gain)),
    }

if __name__ == "__main__":
    print("Running LLM independent view experiment (10 blocks, 2 models)...")
    r = run_experiment(10)
    print(json.dumps(r, indent=2))
