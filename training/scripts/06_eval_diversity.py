import argparse
import asyncio
import re
import sys
import time
import httpx

sys.path.append(".")
from app.routers import questions as q_router
from main import app
from training.topics import differentiation as diff_topic

def _norm(expr: str) -> str:
    return re.sub(r"\s+", "", expr or "").lower()

async def run_diversity_benchmark(n_per_track: int = 8) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver", timeout=60.0) as client:
        for track in ["METHODS", "SPECIALIST"]:
            q_router._RECENT_PROBLEMS.clear()
            seen_latex = set()
            seen_prompts = set()
            rules_seen = set()
            latencies = []

            print(f"\n=== Diversity & Non-Repeat Benchmark: {track} ({n_per_track} consecutive clicks) ===")
            for i in range(1, n_per_track + 1):
                t0 = time.perf_counter()
                resp = await client.post(
                    "/generate-question",
                    data={
                        "board": "VCE",
                        "topic": "differentiation",
                        "track": track,
                        "exam_type": "short-answer",
                    },
                )
                dt = round(time.perf_counter() - t0, 2)
                latencies.append(dt)
                assert resp.status_code == 200, f"HTTP {resp.status_code}: {resp.text}"
                body = resp.json()

                norm_l = _norm(body["question_latex"])
                norm_t = _norm(body["question_text"])
                is_dup = norm_l in seen_latex or norm_t in seen_prompts
                seen_latex.add(norm_l)
                seen_prompts.add(norm_t)

                cls = diff_topic.classify(
                    body["question_text"], body["question_latex"], body["exact_answer_latex"]
                )
                rules_seen.add(cls.rule_composition)
                tag = "DUP " if is_dup else "UNIQ"
                print(
                    f"[{i:02d}/{n_per_track:02d}] {tag} | track={cls.track:10s} | "
                    f"rule={cls.rule_composition:28s} | latex={body['question_latex']} ({dt}s)"
                )

            uniq_pct = len(seen_latex) / n_per_track * 100
            avg_lat = sum(latencies) / len(latencies)
            print(
                f"--> {track} Summary: Unique Latex = {len(seen_latex)}/{n_per_track} ({uniq_pct:.1f}%) | "
                f"Distinct Rule Combos = {len(rules_seen)} | Avg Latency = {avg_lat:.2f}s"
            )

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=8, help="Consecutive requests per track")
    args = parser.parse_args()
    asyncio.run(run_diversity_benchmark(args.n))
