#!/usr/bin/env python3
"""
Saved reproducible evidence for Remark 1 (negative ablation on global non-spatial MIR/flow-cover cuts)
and exact big-M activation tightening ratios across 12 stratified ROB instances (4 S, 4 M, 4 L).
"""
import argparse
import json
import math
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_certificate import parse_dtu_instance_exact
from run_dk12_suite import _assert_lp_optimal, build_merged_lp_structures, _build_highs_lp


def eval_instance(inst_path):
    inst_name = os.path.basename(inst_path)
    d = parse_dtu_instance_exact(inst_path)
    c_lb, c_ub, c_c, rows, tags, meta = build_merged_lp_structures(
        d, cT=1, cO=100, use_rob_lift=True, use_multi_act=True, rob_convention='port1_ov'
    )
    h = _build_highs_lp(c_lb, c_ub, c_c, rows, threads=1, tol=1e-9)
    h.run()
    _assert_lp_optimal(h, f'{inst_name}:flow_cover_lp')
    sol = h.getSolution().col_value
    owu = meta['over_with_under']
    d_idx = meta['delta_idx']

    # Port-1 TEU balance: total port-1 loading TEU vs over-deck residual TEU capacity
    teu_f = [1 if ct[0] == 20 else 2 for ct in d['ctypes']]
    P = d['n_ports']
    L = d['n_locs']
    T = d['n_types']
    over_set = set(d['locs_over'])
    under_set = set(d['locs_under'][l - 1] for l in owu)

    def rob_on_teu_p1(l):
        return sum(sum(d['rob'][(dest, l)][tau] * teu_f[tau] for tau in range(T)) for dest in range(2, P + 1))

    dem_p1_teu = sum(d['demands'][(1, dest)][tau] * teu_f[tau] for dest in range(2, P + 1) for tau in range(T))
    rem_over_teu = sum(max(0, d['cap_teu'][l - 1] - rob_on_teu_p1(l)) for l in over_set)
    req_under_teu = max(0, dem_p1_teu - rem_over_teu)

    # Check global non-spatial cover sum_{l in owu} rem_under_teu(l) * delta_{1,l} >= req_under_teu
    # and pure-cardinality cover sum_{l in owu} delta_{1,l} >= min_hatches
    under_caps = []
    sum_cap_delta = 0.0
    sum_delta = 0.0
    bigm_ratios = []
    for l in owu:
        lu = d['locs_under'][l - 1]
        rem_u = max(0, d['cap_teu'][lu - 1] - rob_on_teu_p1(lu))
        dv = sol[d_idx[(1, l)]]
        under_caps.append(rem_u)
        sum_cap_delta += rem_u * dv
        sum_delta += dv
        if rem_u > 0:
            bigm_ratios.append((2.0 * d['cap_teu'][lu - 1]) / rem_u)

    # Minimum number of hatches needed purely by capacity (largest-first greedy)
    under_caps_sorted = sorted(under_caps, reverse=True)
    acc = 0
    min_hatches = 0
    for cap in under_caps_sorted:
        if acc >= req_under_teu:
            break
        acc += cap
        min_hatches += 1

    # Also check MIR cover cut on sum_l rem_u * delta_{1,l} >= req_under_teu with uniform max cap U_max
    u_max = max(under_caps) if under_caps else 1
    mir_rhs = math.ceil(req_under_teu / u_max) if req_under_teu > 0 else 0

    return {
        'instance': inst_name,
        'dem_p1_teu': dem_p1_teu,
        'rem_over_teu': rem_over_teu,
        'req_under_teu': req_under_teu,
        'min_hatches_global_cover': min_hatches,
        'mir_hatches_lb': mir_rhs,
        'lp_sum_delta_p1': round(sum_delta, 4),
        'lp_sum_cap_delta_p1': round(sum_cap_delta, 2),
        'global_cover_violated': sum_delta < min_hatches - 1e-6,
        'mir_cover_violated': sum_delta < mir_rhs - 1e-6,
        'bigm_to_rem_teu_median': round(statistics.median(bigm_ratios), 3) if bigm_ratios else None,
        'bigm_to_rem_teu_max': round(max(bigm_ratios), 3) if bigm_ratios else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--instance-dir', required=True)
    ap.add_argument('--out-json', required=True)
    args = ap.parse_args()

    names = [
        'S_5_15_70_1.txt', 'S_5_30_80_1.txt', 'S_7_30_70_1.txt', 'S_10_30_80_1.txt',
        'M_5_15_70_1.txt', 'M_5_30_80_1.txt', 'M_7_30_70_1.txt', 'M_10_30_80_1.txt',
        'L_5_15_70_1.txt', 'L_5_30_80_1.txt', 'L_7_30_70_1.txt', 'L_10_30_80_1.txt',
    ]
    t0 = time.time()
    results = []
    for fn in names:
        r = eval_instance(os.path.join(args.instance_dir, fn))
        results.append(r)
        print(f"{fn:18s} req_u={r['req_under_teu']:5d} min_h={r['min_hatches_global_cover']:2d} lp_sum_d={r['lp_sum_delta_p1']:6.2f} viol={r['global_cover_violated']} ratio_med={r['bigm_to_rem_teu_median']} max={r['bigm_to_rem_teu_max']}")
    # Also record Remark 1 diagnostic on L_5_15_70_1 omitting hydrostatic (lcg/vcg/tcg) and shear rows
    d_l5 = parse_dtu_instance_exact(os.path.join(args.instance_dir, 'L_5_15_70_1.txt'))
    c_lb, c_ub, c_c, rows, tags, meta = build_merged_lp_structures(
        d_l5, cT=1, cO=100, use_rob_lift=True, use_multi_act=True, rob_convention='port1_ov'
    )
    keep = [i for i, tg in enumerate(tags) if not (tg.startswith('lcg:') or tg.startswith('vcg:') or tg.startswith('tcg:') or tg.startswith('S_def:'))]
    h_nhs = _build_highs_lp(c_lb, c_ub, c_c, [rows[i] for i in keep], threads=1, tol=1e-9)
    h_nhs.run()
    _assert_lp_optimal(h_nhs, 'L_5_15_70_1.txt:no_hydro_shear_lp')
    sol_nhs = h_nhs.getSolution().col_value
    sum_d_nhs = sum(sol_nhs[meta['delta_idx'][(1, l)]] for l in meta['over_with_under'])
    l5_rec = next(r for r in results if r['instance'] == 'L_5_15_70_1.txt')

    out = {
        'n_instances': len(results),
        'n_global_cover_violated': sum(1 for r in results if r['global_cover_violated']),
        'n_mir_cover_violated': sum(1 for r in results if r['mir_cover_violated']),
        'l5_15_70_1_no_hydro_shear': {
            'instance': 'L_5_15_70_1.txt',
            'min_hatches_global_cover': l5_rec['min_hatches_global_cover'],
            'lp_sum_delta_p1_no_hydro_shear': round(sum_d_nhs, 4),
            'global_cover_violated': sum_d_nhs < l5_rec['min_hatches_global_cover'] - 1e-6,
        },
        'wall_s': round(time.time() - t0, 2),
        'results': results,
    }
    with open(args.out_json, 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=2)
    print('Saved', args.out_json)


if __name__ == '__main__':
    main()
