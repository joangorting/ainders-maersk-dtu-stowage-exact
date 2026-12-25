# Tight Exact Dual Bounds and Solver-Free Rational Certificates for Container-Ship Master Stowage Planning (`v1.0.0`)

**Author:** Anders Houlberg, Ainders Math Lab, Copenhagen, Denmark ([ORCID: 0009-0001-5943-3957](https://orcid.org/0009-0001-5943-3957))  
**Repository:** [https://github.com/joangorting/ainders-maersk-dtu-stowage-exact](https://github.com/joangorting/ainders-maersk-dtu-stowage-exact)  
**Zenodo DOI (`v1.0.0`):** [`10.5281/zenodo.25576786`](https://doi.org/10.5281/zenodo.25576786) (Concept DOI: [`10.5281/zenodo.25576785`](https://doi.org/10.5281/zenodo.25576785))  
**License:** MIT (code, summary logs, and exact rational certificates); CC BY 4.0 (companion manuscript). The upstream 162-instance DTU Maritime Lab benchmark (`10.11583/DTU.22293412`) is licensed under GPL-3.0+ by its original authors and is **not** redistributed in this repository.

---

## Overview & Headline Verified Results

This archive contains the complete, self-contained, independently verifiable code, manuscript, summary data, and **350 compressed exact arbitrary-precision rational certificates** for all 162 instances of the public **DTU Maritime Lab Container Stowage Master Planning Benchmark** (DOI [`10.11583/DTU.22293412`](https://doi.org/10.11583/DTU.22293412), GPL-3.0+).

### Four Exact Polyhedral & Algorithmic Theorems
1. **Theorem 1 — Lossless 28-to-20 Container-Type Aggregation & Exact Dual Lifting:** Reduces cargo columns from `24,850–151,180` to `17,680–107,160` while lifting duals back to the original 28-type problem space with identical objective.
2. **Theorem 2 — Sparse Auxiliary Hydrostatic & Telescoping Shear Recurrence:** Eliminates $O(B)$ triangular shear replication and $3\times$ hydrostatic replication, reducing actual nonzeros by **`7.69×–11.06×`** (median **`9.61×`**) across all 162 instances.
3. **Theorem 3 — Exact ROB-Lifted McCormick Hatch-Overstowage Convex Hull:** Tightens overstowage directly over post-ROB block capacity ceilings $U_V(p,l)$.
4. **Theorem 4 — Split-Direction Multi-Resource Capacity-Weighted Hatch Activation:** Splits loading and discharging across TEU, FEU, reefer, and weight capacities (median activation big-$M$ tightening **`2.14×–2.55×`**, up to **`6.24×`**).
5. **Theorem 5 — Original-Space Unfloored Neumaier–Shcherbina, Phase-I Farkas, and B&B Tree Soundness:** Exact arbitrary-precision rational (`fractions.Fraction`) certification directly in the original 28-type space, valid simultaneously for continuous $x \ge 0$ and integer $x \in \mathbb{Z}_{\ge 0}$.

### Verified Benchmark Results Across All 162 Official DTU Instances ($C^T=1, C^O=100$)
- **Experiment 1 — Dual-Convention 162/162 Exact Certification (`results/full162_summary.json` & `results/full162_literal_c3_summary.json`):**
  - **Physical port-1 ROB (`port1_ov`, $o=0$, 162/162 certified):** Mean ROB root LP gain **`+370.0%`** (range `+77.2%` to `+816.1%`; `+281.1%` at 15% ROB, `+458.9%` at 30% ROB), cutting mean ROB gap to floating-point incumbent from **`77.50%` → `5.33%`** (**`3.80%`** across all 162 instances; `132/162 < 5%`, `58/162 < 1%`). Median tight LP time `6.9 s` (max `60.3 s`); median Neumaier–Shcherbina rounding loss `5.70e-4` (max `4.83e-2`).
  - **Literal ROB overstowage (`literal_c3`, $o=1$, 162/162 certified):** Mean ROB LP gain `+0.11%` (max `+1.46%`), mean gap `0.51%` (`158/162 < 1%`, two 10-port threshold-rounding outliers `M_10_0_80_2` 40.74% and `M_10_15_80_1` 36.41%), max rounding loss `8.92e-3`.
- **Experiment 2 — 27-Instance Controlled Ablation & Matched-Budget 120 s 3-Way HiGHS MIP (`results/ablation_27_summary.json` & `results/mip_baseline_27_fair.json`):**
  - Progressive ROB LP ablation: `2,692.3` (Std) → `4,437.5` (`+66.2%`, Thm 3) → `12,636.0` (**`+381.9%`** cumulative / `+183.4%` incremental, Thm 4); $C^O=20$ sensitivity ROB gain **`+81.3%`**.
  - Matched nominal 120 s 3-way HiGHS 1.16.1 MIP (1 thread/solve, built-in root cuts enabled, explicit `kSolutionStatusFeasible`): `Tight+IPM` finds **`21/27`** incumbents (`2/27` opt), strictly beats `Std+IPM` on **`16/18`** ROB lower bounds (and `Std+Def` on `16/18`), and cuts mean MIP gap on shared ROB incumbents from **`29.9%` → `6.1%`** (`30.7% → 25.3% → 6.2%` across the 6 ROB instances where all three find incumbents).
- **Experiment 3 — 22 Exact IPM Branch-and-Bound Proof Trees (`results/bb18_summary.json` & `results/bb4_multiport_summary.json`):**
  - **22/22** trees verified (**510 leaves**, **21 explicit Phase-I Farkas rays**, cross-checked against Experiment 1 root certificates), cutting the combined 22-instance gap from `5.84%` (Exp. 1 incumbents) / `1.72%` (tree incumbents) → **`0.95%`** (**`16/18`** five-port trees `< 1.0%`).
- **Experiment 4 — Exact Original 28-Type Integer-$x$ Showcase (`results/int28_certs/int28_summary.json`):**
  - **4/4** Small–5 integer stowage plans verified in exact `Fraction` (zero tolerance): two-sided certified integer gaps **`7.69%–19.60%`** (vs `86.7%–87.9%` standard big-$M$ LP).
- **Adversarial Security Suite:** `src/test_verifier_security.py` rejects **50/50** certificate tamper attacks plus **32/32** physical-guard, manifest-immutability, and summary-verification regression units under `python3 -O`.

---

## Scope & Benchmark Provenance
- **Authentic Official Public Benchmark Data (Zero Local Fabrication):** All 162 instances are unmodified files parsed directly from the official DTU Maritime Lab Master Planning benchmark (`10.11583/DTU.22293412.v1`, `StowagePlanning_MasterPlanning_Benchmark.zip`, GPL-3.0+), verified against the read-only 162-file SHA-256 provenance manifest (`types.MappingProxyType`) embedded inside `src/verify_certificate.py`.
- **Benchmark Focus:** Targets the multi-port block-level Master Planning benchmark (`10.11583/DTU.22293412`; Pacino et al. 2011; van Twiller et al. *EJOR* 2024, Section 4.2.1, Eqs. 6–21; `arXiv:2307.07573` Appendix C.1, Eqs. C.1–C.16) under **both** reconstructed remaining-on-board (ROB) overstowage conventions: physical port-1 ROB (`port1_ov`, $o=0$) and literal port-1-exempt ROB (`literal_c3`, $o=1$). Slot-level representative stowage with lashing rods (`RCSPPSuite`; Sivertsen, Reinhardt, and Jensen, *Transp. Res. Part E* 201, 2025) is a distinct problem class outside the Master Planning schema.

---

## Archive Layout
- `paper/dk12_maersk_stowage.tex` & `paper/dk12_maersk_stowage.pdf` — Bit-exact deterministic Tectonic manuscript (`SOURCE_DATE_EPOCH=1798027200`) plus auto-generated `paper/tables/*.tex` and `paper/figures/*.pdf`.
- `src/verify_certificate.py` — **Standalone, solver-free, stdlib-only** exact rational verifier (`fractions.Fraction`, zero third-party imports, `python3 -O` safe, baked 162-file SHA-256 manifest, CLI-pinned weights/convention/integrality, exact summary JSON cross-checking).
- `src/test_verifier_security.py` — Adversarial security & tamper-detection suite (**50/50** certificate attacks + **32/32** physical-guard, manifest-immutability, and summary-verification regression units rejected under `python3 -O`).
- `src/run_dk12_suite.py` — Production benchmark driver (`--mode smoke|full162|ablation|bb18|bb4_multiport`, `--rob-convention port1_ov|literal_c3`).
- `src/run_mip_baseline_27_fair.py` — Matched-budget 120 s 3-way HiGHS MIP comparison (`Std+Default`, `Std+IPM`, `Tight+IPM`, 1 thread, explicit `kSolutionStatusFeasible` check).
- `src/run_int28_showcase.py` — Original 28-type integer-$x$ stowage plan generator & rational certifier.
- `src/run_flow_covers_ablation.py` & `src/compute_sparsity_stats.py` — Reproducible scripts for the 12-instance flow-cover negative ablation and 162-instance sparsity/column-count statistics.
- `src/generate_paper_assets.py` — Deterministic generator for manuscript macros, LaTeX tables, and vector PDF figures.
- `scripts/replay_verify.sh` — One-command offline exact rational replay script (checks `MANIFEST.sha256` + all 350 certificates against summary JSONs including B&B root-certificate cross-checks + 50-attack/32-guard-and-regression security suite).
- `results/` — Verified summary JSONs (`full162_summary.json`, `full162_literal_c3_summary.json`, `ablation_27_summary.json`, `mip_baseline_27_fair.json`, `bb18_summary.json`, `bb4_multiport_summary.json`, `int28_certs/int28_summary.json`, `flow_covers_ablation.json`, `sparsity_stats_162.json`) and 350 compressed exact rational certificates (`certs_162/`, `certs_162_literal_c3/`, `bb_trees_18/`, `bb_trees_mp4/`, `int28_certs/`).
- `LICENSE`, `CITATION.cff`, `PRIOR_ART_AUDIT.md`, `requirements.txt`, `MANIFEST.sha256` (hashes all 381 shipped code, manuscript, table, figure, summary, and certificate files).

---

## One-Command Offline Exact Rational Verification (Zero Third-Party Dependencies)

1. Download the official DTU Maritime Lab Master Planning benchmark (`10.11583/DTU.22293412.v1`, GPL-3.0+) from DTU Data:
   - DOI: [https://doi.org/10.11583/DTU.22293412.v1](https://doi.org/10.11583/DTU.22293412.v1) (direct file: `StowagePlanning_MasterPlanning_Benchmark.zip`)
   - Extract the `Instances/` folder containing all 162 benchmark files to `<DTU_INSTANCES_DIR>`.
2. Run the standalone zero-dependency exact rational verification suite (Python 3.10+ standard library only):

```bash
bash scripts/replay_verify.sh <DTU_INSTANCES_DIR>
```

## AI-Assisted Research & Verification Disclosure

This work was conducted by **Anders Houlberg** (Research Lead, Ainders Math Lab, Copenhagen, Denmark) using Ainders Math Lab's AI-assisted mathematical research and formal-verification workflow, covering literature analysis, search-heuristic engineering, formalization, code synthesis, and independent multi-model adversarial review. Every mathematical claim and certificate in this repository is independently machine-checked by formal proof kernels and/or deterministic external verifiers, and the human author takes full responsibility for the release.
