#!/usr/bin/env python3
"""
Exact 28-type integer-x primal certificate generator for Track DK12.
Produces strictly feasible integer stowage plans (x in Z_+^28, delta in {0,1})
verified directly against ALL original constraints (C.2)-(C.16) in exact Fraction arithmetic.
"""

import argparse
import gzip
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_dk12_suite import (
    _assert_lp_optimal,
    _build_highs_lp,
    build_merged_lp_structures,
    extract_certified_28type_dual,
    merge_types,
)
from verify_certificate import (
    parse_dtu_instance_exact,
    sha256_file,
    verify_certificate_file,
    verify_primal_28type,
)


def disaggregate_20_to_28_integer(d, x_merged_int, new_to_old):
    """Exact lossless integer disaggregation from 20 merged types to 28 original types."""
    P = d['n_ports']
    TR = [(o, dest) for o in range(1, P + 1) for dest in range(o + 1, P + 1)]
    T_m = len(new_to_old)
    x_28 = []
    for t in TR:
        orig_dem = d['demands'][t]
        for m in range(T_m):
            # Collect (l, cnt) for this (t, m)
            allocs = [(l, cnt) for (tt, mm, l), cnt in x_merged_int.items() if tt == t and mm == m and cnt > 0]
            allocs.sort()
            a_idx = 0
            a_rem = allocs[0][1] if allocs else 0
            for orig_tau in new_to_old[m]:
                need = orig_dem[orig_tau]
                while need > 0:
                    while a_rem == 0:
                        a_idx += 1
                        a_rem = allocs[a_idx][1]
                    take = min(need, a_rem)
                    l_cur = allocs[a_idx][0]
                    x_28.append([t[0], t[1], orig_tau, l_cur, int(take)])
                    need -= take
                    a_rem -= take
    return x_28


def generate_exact_int28_primal(inst_path, out_dir, cO=100):
    inst_name = os.path.basename(inst_path)
    inst_sha = sha256_file(inst_path)
    d = parse_dtu_instance_exact(inst_path)
    P, L, B = d['n_ports'], d['n_locs'], d['n_bays']
    T, ctypes, TR, demands, rob, old_to_new, new_to_old = merge_types(d)
    t0 = time.time()

    # 1. Solve root TightLP + certified rational dual
    c_lb1, c_ub1, c_c1, rows1, tags1, meta1 = build_merged_lp_structures(d, cT=1, cO=cO, use_rob_lift=True, use_multi_act=True)
    h1 = _build_highs_lp(c_lb1, c_ub1, c_c1, rows1, threads=2, tol=1e-9)
    h1.run()
    _assert_lp_optimal(h1, f'{inst_name}:int28_root_lp')
    sol1 = h1.getSolution()
    dual_map_28, ns_frac = extract_certified_28type_dual(d, c_lb1, c_ub1, c_c1, rows1, tags1, meta1, sol1.row_dual, cT=1, cO=cO)

    # 2. Try multiple rounding thresholds (0.40 first, matching verified test_fast_int.py!)
    owu = meta1['over_with_under']
    d_idx = meta1['delta_idx']
    for thr in (0.40, 0.35, 0.25, 1e-4):
        cand_fd = {(p, l): (1 if sol1.col_value[d_idx[(p, l)]] >= thr else 0) for p in range(1, P + 1) for l in owu}
        c_lbu, c_ubu, c_cu, rowsu, _, metau = build_merged_lp_structures(d, cT=1, cO=cO, use_rob_lift=True, use_multi_act=True, branch_fixings=cand_fd)
        hu = _build_highs_lp(c_lbu, c_ubu, c_cu, rowsu, threads=2, tol=1e-7)
        hu.setOptionValue('run_crossover', 'on')
        hu.run()
        if hu.modelStatusToString(hu.getModelStatus()) != 'Optimal':
            continue
        fd = cand_fd
        sol_c = hu.getSolution().col_value
        x_c = metau['x_idx']
        res_try = _polish_int28(d, inst_name, inst_sha, inst_path, out_dir, cO, dual_map_28, fd, sol_c, x_c, owu, T, ctypes, TR, demands, rob, new_to_old, t0)
        if res_try is not None:
            return res_try
    return None


def _polish_int28(d, inst_name, inst_sha, inst_path, out_dir, cO, dual_map_28, fd, sol_c, x_c, owu, T, ctypes, TR, demands, rob, new_to_old, t0):
    P, L, B = d['n_ports'], d['n_locs'], d['n_bays']

    # 3. Greedy floor + stability-guided placement + 1-move polish (guaranteed exact feasibility when viol==0 & unp==0)
    teu = [1 if ct[0] == 20 else 2 for ct in ctypes]
    is40 = [ct[0] == 40 for ct in ctypes]
    isR = [ct[2] for ct in ctypes]
    wt = [float(ct[1]) for ct in ctypes]
    under_to_over = {d['locs_under'][l - 1]: l for l in owu}
    over_set = set(owu)

    allowed = {}
    for t in TR:
        for tau in range(T):
            if demands[t][tau] > 0:
                als = []
                for l in range(1, L + 1):
                    if isR[tau] and d['cap_reefer'][l - 1] == 0:
                        continue
                    if is40[tau] and d['cap_feu'][l - 1] == 0:
                        continue
                    if d['cap_teu'][l - 1] == 0:
                        continue
                    if l in under_to_over:
                        lo = under_to_over[l]
                        if fd.get((t[0], lo), 1) == 0 or fd.get((t[1], lo), 1) == 0:
                            continue
                    als.append(l)
                allowed[(t, tau)] = als

    x_int = {}
    for k, ci in x_c.items():
        fv = int(math.floor(sol_c[ci] + 1e-9))
        if fv > 0:
            x_int[k] = fv

    u_teu = [[0] * (L + 1) for _ in range(P)]
    u_feu = [[0] * (L + 1) for _ in range(P)]
    u_r = [[0] * (L + 1) for _ in range(P)]
    u_w = [[0.0] * (L + 1) for _ in range(P)]
    bay_w = [[0.0] * (B + 1) for _ in range(P)]
    m_lcg = [0.0] * P
    m_vcg = [0.0] * P
    m_tcg = [0.0] * P

    lw_lcg = sum(float(d['bay_lw'][b] * d['bay_lcg'][b]) for b in range(B))
    lw_vcg = sum(float(d['bay_lw'][b] * d['bay_vcg'][b]) for b in range(B))
    lw_tcg = sum(float(d['bay_lw'][b] * d['bay_tcg'][b]) for b in range(B))
    loc_lcg = [0.0] + [float(v) for v in d['loc_lcg']]
    loc_vcg = [0.0] + [float(v) for v in d['loc_vcg']]
    loc_tcg = [0.0] + [float(v) for v in d['loc_tcg']]
    loc_bay = [0] + list(d['loc_bay'])
    cap_teu = [0] + list(d['cap_teu'])
    cap_feu = [0] + list(d['cap_feu'])
    cap_r = [0] + list(d['cap_reefer'])
    cap_w = [0.0] + [float(v) for v in d['cap_weight']]

    for p in range(1, P):
        m_lcg[p] = lw_lcg
        m_vcg[p] = lw_vcg
        m_tcg[p] = lw_tcg
        for b in range(1, B + 1):
            bay_w[p][b] = float(d['bay_lw'][b - 1] - d['bay_buoy'][p - 1][b - 1])
        for l in range(1, L + 1):
            b = loc_bay[l]
            for dest in range(p + 1, P + 1):
                arr = rob[(dest, l)]
                for tau in range(T):
                    cnt = arr[tau]
                    if cnt:
                        u_teu[p][l] += cnt * teu[tau]
                        if is40[tau]:
                            u_feu[p][l] += cnt
                        if isR[tau]:
                            u_r[p][l] += cnt
                        wv = cnt * wt[tau]
                        u_w[p][l] += wv
                        bay_w[p][b] += wv
                        m_lcg[p] += wv * loc_lcg[l]
                        m_vcg[p] += wv * loc_vcg[l]
                        m_tcg[p] += wv * loc_tcg[l]

    def add_item(t, tau, l, dn):
        b = loc_bay[l]
        dt_v = dn * teu[tau]
        dw = dn * wt[tau]
        for p in range(t[0], t[1]):
            u_teu[p][l] += dt_v
            if is40[tau]:
                u_feu[p][l] += dn
            if isR[tau]:
                u_r[p][l] += dn
            u_w[p][l] += dw
            bay_w[p][b] += dw
            m_lcg[p] += dw * loc_lcg[l]
            m_vcg[p] += dw * loc_vcg[l]
            m_tcg[p] += dw * loc_tcg[l]

    for (t, tau, l), cnt in x_int.items():
        add_item(t, tau, l, cnt)

    lcg_lo = [0.0] + [float(d['min_lcg'][p - 1] * d['disp'][p - 1]) for p in range(1, P)]
    lcg_hi = [0.0] + [float(d['max_lcg'][p - 1] * d['disp'][p - 1]) for p in range(1, P)]
    vcg_hi = [0.0] + [float(d['max_vcg'][p - 1] * d['disp'][p - 1]) for p in range(1, P)]
    tcg_lo = [0.0] + [float(d['min_tcg'][p - 1] * d['disp'][p - 1]) for p in range(1, P)]
    tcg_hi = [0.0] + [float(d['max_tcg'][p - 1] * d['disp'][p - 1]) for p in range(1, P)]
    sh_lo = [0.0] + [float(v) for v in d['bay_min_shear']]
    sh_hi = [0.0] + [float(v) for v in d['bay_max_shear']]

    def can_fit(t, tau, l):
        for p in range(t[0], t[1]):
            if u_teu[p][l] + teu[tau] > cap_teu[l]:
                return False
            if is40[tau] and u_feu[p][l] + 1 > cap_feu[l]:
                return False
            if isR[tau] and u_r[p][l] + 1 > cap_r[l]:
                return False
            if u_w[p][l] + wt[tau] > cap_w[l] + 1e-9:
                return False
        return True

    def violation():
        v = 0.0
        for p in range(1, P):
            if m_lcg[p] < lcg_lo[p]:
                v += (lcg_lo[p] - m_lcg[p]) / 100.0
            if m_lcg[p] > lcg_hi[p]:
                v += (m_lcg[p] - lcg_hi[p]) / 100.0
            if m_vcg[p] > vcg_hi[p]:
                v += (m_vcg[p] - vcg_hi[p]) / 100.0
            if m_tcg[p] < tcg_lo[p]:
                v += (tcg_lo[p] - m_tcg[p]) / 10.0
            if m_tcg[p] > tcg_hi[p]:
                v += (m_tcg[p] - tcg_hi[p]) / 10.0
            s = 0.0
            for b in range(1, B + 1):
                s += bay_w[p][b]
                if s < sh_lo[b]:
                    v += (sh_lo[b] - s)
                if s > sh_hi[b]:
                    v += (s - sh_hi[b])
        return v

    rem_items = []
    for t in TR:
        for tau in range(T):
            if demands[t][tau] > 0:
                placed = sum(x_int.get((t, tau, l), 0) for l in range(1, L + 1))
                rem = demands[t][tau] - placed
                if rem > 0:
                    rem_items.append(((isR[tau], is40[tau], wt[tau]), t, tau, rem))
    rem_items.sort(reverse=True)

    for _, t, tau, rem in rem_items:
        cands = allowed[(t, tau)]
        for _ in range(rem):
            best_l = None
            best_sc = (1e18, 1e18)
            for l in cands:
                if not can_fit(t, tau, l):
                    continue
                ho_pen = sum(cO for p in range(t[0] + 1, t[1]) if l in over_set and fd.get((p, l), 0) == 1)
                add_item(t, tau, l, 1)
                vv = violation()
                add_item(t, tau, l, -1)
                fp = -(sol_c[x_c[(t, tau, l)]] - math.floor(sol_c[x_c[(t, tau, l)]])) if (t, tau, l) in x_c else 0.0
                sc = (ho_pen + vv * 100.0, fp)
                if sc < best_sc:
                    best_sc = sc
                    best_l = l
            if best_l is None:
                return None
            x_int[(t, tau, best_l)] = x_int.get((t, tau, best_l), 0) + 1
            add_item(t, tau, best_l, 1)

    cur_v = violation()
    for _ in range(250):
        if cur_v <= 1e-9:
            break
        improved = False
        for (t, tau, l1), cnt in list(x_int.items()):
            if cnt <= 0:
                continue
            add_item(t, tau, l1, -1)
            best_l2 = None
            best_v = cur_v - 1e-9
            for l2 in allowed[(t, tau)]:
                if l2 == l1 or not can_fit(t, tau, l2):
                    continue
                ho1 = sum(cO for p in range(t[0] + 1, t[1]) if l1 in over_set and fd.get((p, l1), 0) == 1)
                ho2 = sum(cO for p in range(t[0] + 1, t[1]) if l2 in over_set and fd.get((p, l2), 0) == 1)
                if ho2 > ho1:
                    continue
                add_item(t, tau, l2, 1)
                vv = violation()
                add_item(t, tau, l2, -1)
                if vv < best_v:
                    best_v = vv
                    best_l2 = l2
            if best_l2 is not None:
                x_int[(t, tau, l1)] -= 1
                if x_int[(t, tau, l1)] == 0:
                    del x_int[(t, tau, l1)]
                x_int[(t, tau, best_l2)] = x_int.get((t, tau, best_l2), 0) + 1
                add_item(t, tau, best_l2, 1)
                cur_v = best_v
                improved = True
                if cur_v <= 1e-9:
                    break
            else:
                add_item(t, tau, l1, 1)
        if not improved:
            break

    if cur_v > 1e-9:
        return None

    x_28 = disaggregate_20_to_28_integer(d, x_int, new_to_old)
    delta_json = {f'{p}:{l}': int(fd[(p, l)]) for p in range(1, P + 1) for l in owu}

    primal_payload = {
        'x': x_28,
        'delta': delta_json,
    }
    exact_obj, _, _ = verify_primal_28type(
        d, primal_payload, cT=1, cO=cO, require_integer_x=True, rob_convention='port1_ov'
    )
    primal_payload['claimed_obj'] = [exact_obj.numerator, exact_obj.denominator]

    cert = {
        'schema': 'dk12-exact-rational-primal28-v2',
        'instance': inst_name,
        'instance_sha256': inst_sha,
        'rob_convention': 'port1_ov',
        'cT': 1,
        'cO': cO,
        'certificate_type': 'primal_28type',
        'primal_require_integer_x': True,
        'dual': dual_map_28,
        'primal': primal_payload,
    }
    out_path = os.path.join(out_dir, inst_name.replace('.txt', '_int28.json.gz'))
    with gzip.open(out_path, 'wt', encoding='utf-8') as f:
        json.dump(cert, f, separators=(',', ':'))

    # Immediately verify with standalone exact rational verifier!
    vres = verify_certificate_file(
        out_path,
        instance_dir=os.path.dirname(inst_path),
        expected_cT=1,
        expected_cO=cO,
        expected_rob_convention='port1_ov',
        require_integer_x=True,
    )
    vres['time_s'] = round(time.time() - t0, 2)
    vres['cert_file'] = os.path.basename(out_path)
    return vres


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--instance-dir', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--instances', nargs='+', required=True)
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    results = []
    attempted = list(args.instances)
    failed = []
    for fn in attempted:
        p = os.path.join(args.instance_dir, fn)
        r = generate_exact_int28_primal(p, args.out_dir, cO=100)
        if r is not None:
            print(f'VERIFIED EXACT 28-TYPE INT PRIMAL {fn}: {json.dumps(r)}')
            results.append(r)
        else:
            failed.append(fn)
            print(f'SKIPPED {fn}: greedy polisher did not reach 0 violation')
    with open(os.path.join(args.out_dir, 'int28_summary.json'), 'w', encoding='utf-8') as f:
        json.dump({
            'attempted': attempted,
            'failed': failed,
            'n_attempted': len(attempted),
            'n_failed': len(failed),
            'n_verified': len(results),
            'results': results,
        }, f, indent=2)


if __name__ == '__main__':
    main()
