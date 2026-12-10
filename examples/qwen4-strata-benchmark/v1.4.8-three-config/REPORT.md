# LAPO v1.4.8 — Three-Configuration Benchmark Report (Qwen4 on Strata)
> **Scope & Sample Size:** Exploratory controlled comparison (`N=1` per configuration) executed on **LAPO v1.4.8** against **Strata 0.2.29** (`q4_lite 0.1.77`, CUDA) running `qwen4-35b-a3b-gsq-rco-iq3_xxs`. This series is separate from the historical `v1.4.7` two-run archive and does not replace or alter those records.
---
## 1. Environment & Control Verification
All three runs were verified directly against their `.orchestrator/project_settings.json` and `.orchestrator/usage.json` files (`project_settings differences: NONE`, `usage.json env differences: NONE`). Sanitized, secret-free copies of the control settings are archived alongside each run (`project_settings.sanitized.json`) for independent audit:
| Parameter | Verified Value (Runs A, B, C) | Source |
| :--- | :--- | :--- |
| **LAPO Version** | `1.4.8` | Repository / runtime |
| **Strata Versions** | App `0.2.29` / Control `0.1.78` / Engine `q4_lite 0.1.77` (`cuda`) | `usage.json` (`component_versions`) |
| **Model & Source** | `qwen4-35b-a3b-gsq-rco-iq3_xxs` (`strata_pack`, `engine_family: qwen4`) | `usage.json` (`runtime_capabilities`) |
| **Context Capacity** | `524,288` tokens (`512K`, `context_setting: "auto"`) | `usage.json` & `project_settings.sanitized.json` |
| **LAPO Inference Settings** | `temperature=1.0`, `seed=42`, `reasoning_effort="xhigh"`, `reasoning_budget_tokens=null`, `qwen4_sampling_profile=true`, `max_gen_tokens=65536`, `tool_protocol="auto"`, `thought_watchdog_max_chars=131072` | `project_settings.sanitized.json` ([A](run_a_baseline/project_settings.sanitized.json) · [B](run_b_loop2step/project_settings.sanitized.json) · [C](run_c_dflash2/project_settings.sanitized.json)) |
| **Host Hardware (Operator-Declared)** | NVIDIA GeForce RTX 4070 (12 GB VRAM), Intel Core i5-13600K, 32 GB RAM | Operator environment |
| **Workload** | 9-phase interactive Three.js PBR 3D flower web app + PowerShell single-file bundler (`realistic-3d-flower.html`) | `usage.json` (`phase_engine_telemetry`) |
---
## 2. Configuration Definitions & Run A Loop Ambiguity
Because Strata Desktop's `/metrics` proxy returned HTTP `200 text/html` in all three runs (`strata_metrics_fetch.reason = "html_proxy_response"`), engine loop and drafting states were **not independently observed** via runtime telemetry. Strata Desktop UI screenshots were reviewed locally by the operator before each run and are **not bundled** in this repository.
> **Important Caveat on Run A (`Loop` State Ambiguity):** In the operator's pre-load Strata Desktop UI view for **Run A**, the top quick-controls panel showed `LOOP (2 STEPS): Off` and `DRAFTING: Auto (recommended)`, whereas the lower `Native engine settings` section simultaneously displayed `Loop (2 steps): On` and `Draft layer (MTP): auto`. Because engine `/metrics` telemetry was unavailable, the effective runtime Loop state of Run A is **not independently verified**. Consequently, comparisons **A vs. B** and **A vs. C** must be read strictly as **operator-intended configuration comparisons**, not conclusively proven causal isolation of Loop or DFlash2.
| Run | Operator-Intended Configuration | Operator-Observed Strata UI Notes (Not Archived as Images) | Analytical Role |
| :--- | :--- | :--- | :--- |
| **Run A** | `Loop: Off`, `Drafting: Auto / MTP Auto` | Top panel: `LOOP (2 STEPS): Off`, `DRAFTING: Auto (recommended)`. Lower native panel showed `Loop (2 steps): On` and `Draft layer (MTP): auto` (**unresolved UI discrepancy**; `/metrics` unavailable). | **Operator-intended Baseline** |
| **Run B** | `Loop: 2 Steps On`, `Drafting: Off / MTP Auto` | Top panel: `LOOP (2 STEPS): On`, `DRAFTING: Off`. Lower native panel showed `Draft layer (MTP): auto` and `Loop (2 steps): On`. | **Operator-intended Loop comparison vs. A** |
| **Run C** | `Loop: Off`, `Drafting: DFlash2` | Both top and lower native panels consistently showed `LOOP (2 STEPS): Off` and `DRAFTING / Draft layer (MTP): DFlash2`. | **Operator-intended DFlash2 comparison vs. A** |
---
## 3. Measured Results (`N=1` per Configuration)
| Metric | Run A — Baseline | Run B — Loop (2 Steps) | Run C — DFlash2 | Source & Type |
| :--- | ---: | ---: | ---: | :--- |
| **Wall-Clock Runtime (s)** | `6,358.41 s` | `12,855.91 s` | `5,834.86 s` | Directly recorded (`usage.json`) |
| **Wall-Clock Runtime (min)** | `105.97 min` | `214.27 min` | `97.25 min` | Calculated (`elapsed_seconds / 60`) |
| **End-to-End Completion Throughput** | `59.01 tok/s` | `36.29 tok/s` | `73.73 tok/s` | Calculated (`completion_tokens / elapsed_seconds`; **not** engine decode speed) |
| **Completion Tokens** | `375,216` | `466,494` | `430,221` | Directly recorded (`usage.json`) |
| **Reasoning Tokens** | `278,060` (`74.11%`, est.) | `356,857` (`76.50%`, est.) | `294,764` (`68.51%`, exact) | Directly recorded + calculated share |
| **Non-Reasoning Completion Tokens** | `97,156` | `109,637` | `135,457` | Calculated (`completion - reasoning`) |
| **Prompt Tokens (Total)** | `6,200,692` | `7,554,294` | `8,626,979` | Directly recorded (`usage.json`) |
| **Prompt Tokens Reused (KV Cache)** | `5,828,112` (`93.99%`) | `7,213,896` (`95.49%`) | `8,244,450` (`95.57%`) | Recorded + calculated (`reused / prompt_tokens`) |
| **Model Requests / Tool Calls** | `153` / `192` | `209` / `265` | `219` / `295` | Directly recorded (`usage.json`) |
| **Inline `<file>` Writes** | `0` | `1` | `0` | Directly recorded (`usage.json`) |
| **Completed Phases** | `9 / 9` | `9 / 9` | `9 / 9` | Directly recorded (`phase_engine_telemetry`) |
| **Errors / Retries / Compactions** | `0` / `0` / `0` | `0` / `0` / `0` | `0` / `0` / `0` | Directly recorded (`usage.json`) |
| **Thought Watchdog Triggers** | `2` | `3` | `0` | Directly recorded (`usage.json`) |
| **History Chars Compacted** | `1,219,089` | `1,463,235` | `1,313,362` | Directly recorded (`usage.json`) |
| **HTML Artifact Size (Git LF)** | `100,205 B` (`97.86 KB`) | `107,877 B` (`105.35 KB`) | `115,873 B` (`113.16 KB`) | Measured on committed LF `.html` blob |
| **HTML Artifact Validation (`node --check`)** | `passed` (9/9 checks) | `passed` (9/9 checks) | `passed` (9/9 checks) | `lapo.benchmark_artifacts` (syntax + SHA-256) |
| **Machine-Captured GPU Telemetry** | `unavailable` | `unavailable` | `unavailable` | `system_hardware_snapshot: null` |
### Artifact SHA-256 Checksums & Archived Files (Git LF Blobs)
All archived `.html` and `.json` files under this directory are pinned to `LF` line endings via [`.gitattributes`](.gitattributes) so byte sizes and SHA-256 digests match identically on GitHub, Linux, and Windows checkouts:
- **Run A:** [`realistic-3d-flower.html`](run_a_baseline/realistic-3d-flower.html) (`100,205 B`, `sha256: 3657085080a9d89ce5c7ca7d5f331e4051943b9f65af205230907d983c31b8c4`) · [`usage.json`](run_a_baseline/usage.json) · [`project_settings.sanitized.json`](run_a_baseline/project_settings.sanitized.json) · [`artifact_hashes.json`](run_a_baseline/artifact_hashes.json)
- **Run B:** [`realistic-3d-flower.html`](run_b_loop2step/realistic-3d-flower.html) (`107,877 B`, `sha256: a80d1e43d5bbe6fbb1dcec8a0ac1e1a1d0cfacff9550e6ce7d4b997225a37e75`) · [`usage.json`](run_b_loop2step/usage.json) · [`project_settings.sanitized.json`](run_b_loop2step/project_settings.sanitized.json) · [`artifact_hashes.json`](run_b_loop2step/artifact_hashes.json)
- **Run C:** [`realistic-3d-flower.html`](run_c_dflash2/realistic-3d-flower.html) (`115,873 B`, `sha256: a3ae87fb3a95abae5e44483bbc8526e0c296ac566912e972311653680bbe07f7`) · [`usage.json`](run_c_dflash2/usage.json) · [`project_settings.sanitized.json`](run_c_dflash2/project_settings.sanitized.json) · [`artifact_hashes.json`](run_c_dflash2/artifact_hashes.json)
---
## 4. Pairwise Comparison & Analytical Interpretation
Formula used for percentage change: `((Target - Reference) / Reference) * 100`.
Formula used for end-to-end throughput: `completion_tokens / elapsed_seconds`.
| Comparison | Analytical Scope (Operator-Intended) | Wall-Clock Delta | End-to-End Throughput Delta | Completion Tokens Delta | Requests / Tool Calls Delta |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **A -> B** | **Intended to compare enabling Loop (2 steps)** *(operator-declared; subject to Run A UI Loop discrepancy & Run B top-panel `DRAFTING: Off`)* | `+6,497.50 s` (`+102.19%`, `2.02x` slower) | `-22.72 tok/s` (`-38.51%`) | `+91,278` (`+24.33%`) | `+36.60%` / `+38.02%` |
| **A -> C** | **Intended to compare DFlash2 vs. Baseline** *(operator-declared; subject to Run A UI Loop discrepancy & unavailable `/metrics`)* | `-523.55 s` (`-8.23%`, `1.09x` faster) | `+14.72 tok/s` (`+24.95%`, `1.25x`) | `+55,005` (`+14.66%`) | `+43.14%` / `+53.65%` |
| **B -> C** | **Comparison of two complete operating configurations** *(changes both Loop and Drafting; NOT an isolated DFlash2 measurement)* | `-7,021.05 s` (`-54.61%`, `2.20x` faster) | `+37.45 tok/s` (`+103.20%`, `2.03x`) | `-36,273` (`-7.78%`) | `+4.78%` / `+11.32%` |
### Key Takeaways
1. **A vs. B (Operator-intended Loop comparison):** Under the operator-intended Loop configuration, end-to-end completion throughput dropped by `38.51%` alongside `+24.33%` more completion tokens and `+38.02%` more tool calls, leading to `+102.19%` longer wall-clock runtime (`214.27 min` vs. `105.97 min`). Because Run A's Strata UI showed an unresolved top/bottom Loop mismatch and `/metrics` was unavailable, this difference cannot be conclusively isolated to Loop alone without verified engine telemetry.
2. **A vs. C (Operator-intended DFlash2 comparison):** Under the operator-intended DFlash2 configuration, end-to-end completion throughput rose by `+24.95%` (`73.73` vs. `59.01 tok/s`). Even though Run C produced `+14.66%` more completion tokens across `+53.65%` more tool calls, it finished `8.73 min` (`8.23%`) faster than Run A with `0` thought watchdog triggers (vs. `2` in Run A). This comparison likewise inherits the Run A baseline Loop caveat.
3. **B vs. C (Combined configuration comparison):** Switching from Run B (`Loop On / Drafting Off`) to Run C (`Loop Off / DFlash2`) cut total runtime by `54.61%` (`2.20x` faster) and raised end-to-end throughput by `103.20%` (`2.03x`). Because two variables changed simultaneously, this compares two complete operating configurations and must **not** be attributed solely to DFlash2.
---
## 5. Per-Phase Wall-Clock Breakdown
Derived from `started_at` and `ended_at` in `usage.json` (`phase_engine_telemetry`):
| Phase | Target File | Run A (s) | Run B (s) | Run C (s) |
| :--- | :--- | ---: | ---: | ---: |
| **Phase 1** | `ARCHITECTURE.md` | `292.45` | `420.14` | `255.17` |
| **Phase 2** | `index.html` | `168.81` | `1,025.52` | `247.15` |
| **Phase 3** | `src/sceneSetup.js` | `933.66` | `995.98` | `417.10` |
| **Phase 4** | `src/textures.js` | `288.50` | `2,383.07` | `579.98` |
| **Phase 5** | `src/materials.js` | `425.22` | `1,555.84` | `263.86` |
| **Phase 6** | `src/flowerParts.js` | `932.99` | `2,885.39` | `866.26` |
| **Phase 7** | `src/flowerAssembly.js` | `2,193.51` | `2,270.20` | `2,380.03` |
| **Phase 8** | `src/main.js` | `785.85` | `399.60` | `575.07` |
| **Phase 9** | `bundle.ps1` | `337.39` | `919.99` | `250.20` |
| **Total (sum of phases)** | — | `6,358.38` | `12,855.73` | `5,834.82` |
---
## 6. Reliability & Manual Visual Artifact Review
- **Session Stability:** All three runs completed `9/9` phases with `0` errors, `0` retries, and `0` context compactions. Thought Watchdog intervened cleanly `2` times in Run A, `3` times in Run B, and `0` times in Run C.
- **Run A (Manual Browser Review):** Functional controls and solid dewdrop placement on stem leaves, with minor visual defects: asymmetric inner stamens inside the bud, weaker stem-leaf geometry, and a non-collapsible settings panel.
- **Run B (Manual Browser Review):** High detail on upper petals, anthers, and stamens, with minor defects: stem-leaf placement issues, non-functional `Auto-Rotate` toggle, slider numeric readouts not updating visually while values applied, and misplaced dewdrops. *Operational note:* During Run B, the model wrote some temporary files to `E:\Flower` (referenced in prompt text) rather than staying strictly inside `E:\Flower_RunB_1.4.8`.
- **Run C (Manual Browser Review):** Best fully open bloom appearance among the three runs, with synchronized sepal opening/closing during bloom animation; minor defects included stem-leaf alignment, slightly misplaced dewdrops on stem leaves (good on the bud), and slight stamen protrusion when fully closed.
---
## 7. Evidence Limitations
1. **No Machine-Captured Hardware Telemetry:** `lapo.benchmark_capture` was not started before these runs, and `system_hardware_snapshot` is `null` in all three `usage.json` files. GPU temperature, power draw, VRAM usage, and wall-plug energy are therefore **unavailable** as machine-captured evidence (manual operator observations are excluded from the primary measured table).
2. **Unavailable Engine `/metrics` Telemetry & Run A UI Discrepancy:** Strata Desktop returned an HTML page on `/metrics` (`strata_metrics_fetch.reason = "html_proxy_response"`), so `strata_telemetry_delta` and `observed_runtime_mode` are unavailable. Additionally, Run A exhibited an unresolved Strata UI discrepancy (`LOOP (2 STEPS): Off` vs. lower native `Loop (2 steps): On`), and Strata UI screenshots are not archived in the repository.
3. **Single-Run Sample Size (`N=1`):** Each configuration was executed once; results show directional behavior on this workload and are not statistically significant multi-trial measurements.
4. **End-to-End Throughput vs. Engine Decode Speed:** Reported `tok/s` values equal `completion_tokens / elapsed_seconds` across the entire multi-phase session (including tool calls and verification overhead), not raw engine decoder speed.
5. **External CDN Dependency & Syntax-Only Automated Validation:** All three HTML outputs import Three.js from `https://unpkg.com/three@0.170.0/` (not fully offline). Automated `node --check` verifies JavaScript syntax only; visual inspection was performed manually in a browser.
