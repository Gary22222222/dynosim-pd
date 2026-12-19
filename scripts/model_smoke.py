#!/usr/bin/env python3
"""Target-model single-GPU correctness smoke. Not a latency benchmark."""
import datetime
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import time


def main():
    p = Path(__file__).resolve().parent.parent
    version = json.loads((p / "configs/versions.json").read_text())
    job_id = os.environ["SLURM_JOB_ID"]
    out = p / "results" / ("model-smoke-" + job_id)
    out.mkdir(exist_ok=False)
    manifest = {"kind": "target_model_correctness_smoke", "model": version["model_id"], "revision": version["model_revision"], "job_id": job_id, "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(), "status": "started", "hardware_latency_benchmark": False, "pd_validated": False, "dtype": "bfloat16", "tp": 1, "context_length": 4096, "enforce_eager": True, "seed": 42}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    try:
        from vllm import LLM, SamplingParams
        import torch
        assert torch.cuda.is_available()
        manifest["packages"] = {d.metadata["Name"]: d.version for d in importlib.metadata.distributions()}
        model = LLM(model=version["model_id"], revision=version["model_revision"], tokenizer_revision=version["model_revision"], dtype="bfloat16", tensor_parallel_size=1, max_model_len=4096, max_num_seqs=2, gpu_memory_utilization=0.85, enforce_eager=True, enable_prefix_caching=True, seed=42)
        tokenizer = model.get_tokenizer()
        prompt = tokenizer.apply_chat_template([{"role": "user", "content": "What is 2 + 2? Answer briefly."}], tokenize=False, add_generation_prompt=True, enable_thinking=False)
        results = model.generate([prompt], SamplingParams(temperature=0, max_tokens=32), use_tqdm=False)
        assert len(results) == 1 and results[0].outputs and len(results[0].outputs[0].token_ids) > 0, "Empty generation"
        answer = results[0].outputs[0]
        (out / "generation.json").write_text(json.dumps({"prompt": prompt, "prompt_token_ids": results[0].prompt_token_ids, "output_text": answer.text, "output_token_ids": list(answer.token_ids), "finish_reason": answer.finish_reason}, indent=2) + "\n")
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=uuid,name,memory.total,memory.used,driver_version", "--format=csv"], capture_output=True, text=True, check=True)
        (out / "gpu-loaded.csv").write_text(gpu.stdout)
        manifest["status"] = "completed"
        manifest["semantic_answer_reviewed"] = False
        print("Target model generated", len(answer.token_ids), "tokens; evidence:", out, flush=True)
    except Exception as exc:
        manifest["status"] = "failed"
        manifest["error"] = repr(exc)
        raise
    finally:
        manifest["finished_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

if __name__ == "__main__":
    main()
