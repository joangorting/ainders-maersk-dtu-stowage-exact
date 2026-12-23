#!/usr/bin/env python3
"""
Matched-budget same-hardware HiGHS MIP comparison across the 27-instance stratified ablation slice.
Compares three configurations at the EXACT SAME time limit (default 120s, threads=1, built-in
HiGHS root cuts and primal heuristics enabled, all sharing Theorems 1-2):
  1. std_mip_default: Std big-M formulation with HiGHS default MIP LP solver ('choose')
  2. std_mip_ipm:     Std big-M formulation with mip_lp_solver='ipm'
  3. tight_mip_ipm:   Tightened formulation (Theorems 3-4) with mip_lp_solver='ipm'

Explicitly checks `primal_solution_status == kSolutionStatusFeasible` (2) and records
both primal and dual solution statuses in the output JSON.
"""
import argparse
import concurrent.futures
import json
import math
import os
import sys
import time

import highspy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_certificate import parse_dtu_instance_exact
from run_dk12_suite import build_merged_lp_structures, _build_highs_lp

FEASIBLE_STATUS = int(highspy.SolutionStatus.kSolutionStatusFeasible)


def run_one_fair_mip(args):
    inst_path, mip_tl = args
    inst_name = os.path.basename(inst_path)
    d = parse_dtu_instance_exact(inst_path)
    out = {'instance': inst_name}
    configs = [
        ('std_mip_default', False, False, None),
        ('std_mip_ipm', False, False, 'ipm'),
        ('tight_mip_ipm', True, True, 'ipm'),
    ]
    for label, rl, ma, lp_solver in configs:
        t0 = time.time()
        c_lb, c_ub, c_c, rows, _, meta = build_merged_lp_structures(
            d, cT=1, cO=100, use_rob_lift=rl, use_multi_act=ma, rob_convention='port1_ov'
        )
        delta_cols = sorted(meta['delta_idx'].values())
        h = _build_highs_lp(c_lb, c_ub, c_c, rows, threads=1, mip_delta_cols=delta_cols, time_limit=mip_tl)
        if lp_solver is not None:
            h.setOptionValue('mip_lp_solver', lp_solver)
        h.run()
        info = h.getInfo()
        st = h.modelStatusToString(h.getModelStatus())
        pstat = int(info.primal_solution_status)
        dstat = int(info.dual_solution_status)
        obj = float(info.objective_function_value)
        has_inc = (pstat == FEASIBLE_STATUS) and math.isfinite(obj) and abs(obj) < 1e20
        lb = float(info.mip_dual_bound)
        out[f'{label}_status'] = st
        out[f'{label}_primal_status'] = pstat
        out[f'{label}_dual_status'] = dstat
        out[f'{label}_ub'] = obj if has_inc else None
        out[f'{label}_lb'] = lb if math.isfinite(lb) and abs(lb) < 1e20 else None
        out[f'{label}_nodes'] = int(info.mip_node_count)
        out[f'{label}_time'] = round(time.time() - t0, 2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--instance-dir', required=True)
    ap.add_argument('--ablation-json', required=True)
    ap.add_argument('--out-json', required=True)
    ap.add_argument('--mip-tl', type=float, default=120.0)
    ap.add_argument('--workers', type=int, default=8)
    args = ap.parse_args()

    with open(args.ablation_json, 'r', encoding='utf-8') as f:
        ab = json.load(f)

    tasks = [(os.path.join(args.instance_dir, r['instance']), args.mip_tl) for r in ab['results']]
    t0 = time.time()
    results = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
        for i, res in enumerate(ex.map(run_one_fair_mip, tasks), 1):
            results.append(res)
            dlb = f"{res['std_mip_default_lb']:.1f}" if res['std_mip_default_lb'] is not None else "None"
            dub = f"{res['std_mip_default_ub']:.1f}" if res['std_mip_default_ub'] is not None else "None"
            slb = f"{res['std_mip_ipm_lb']:.1f}" if res['std_mip_ipm_lb'] is not None else "None"
            sub = f"{res['std_mip_ipm_ub']:.1f}" if res['std_mip_ipm_ub'] is not None else "None"
            tlb = f"{res['tight_mip_ipm_lb']:.1f}" if res['tight_mip_ipm_lb'] is not None else "None"
            tub = f"{res['tight_mip_ipm_ub']:.1f}" if res['tight_mip_ipm_ub'] is not None else "None"
            print(
                f"[{i:2d}/{len(tasks)}] {res['instance']:16s} | "
                f"Std+Def: LB={dlb:>8s} UB={dub:>8s} (p={res['std_mip_default_primal_status']}) | "
                f"Std+IPM: LB={slb:>8s} UB={sub:>8s} (p={res['std_mip_ipm_primal_status']}) | "
                f"Tight+IPM: LB={tlb:>8s} UB={tub:>8s} (p={res['tight_mip_ipm_primal_status']}) "
                f"[{time.time()-t0:.1f}s]"
            )

    with open(args.out_json, 'w', encoding='utf-8') as f:
        json.dump({
            'configs': ['std_mip_default', 'std_mip_ipm', 'tight_mip_ipm'],
            'feasible_primal_status_code': FEASIBLE_STATUS,
            'mip_tl': args.mip_tl,
            'n_instances': len(results),
            'total_wall_s': round(time.time() - t0, 2),
            'results': results,
        }, f, indent=2)
    print(f"Saved {args.out_json} in {time.time()-t0:.1f}s")


if __name__ == '__main__':
    main()
