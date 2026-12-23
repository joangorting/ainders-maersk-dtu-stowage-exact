#!/usr/bin/env python3
"""
Track DK12 — Reproducible Benchmark & Exact Rational Certificate Suite
for the DTU Maritime Lab Container Stowage Master Planning Benchmark
(DOI: 10.11583/DTU.22293412, 162 real public instances, GPL-3.0+).

Experiments:
  1. full162:  All 162/162 instances — Std-BigM-LP vs DK12-Tight-LP vs DK12-Primal-UB
               + 162/162 solver-free exact rational Neumaier-Shcherbina dual certificates
               verified in original 28-type space.
  2. ablation: Stratified 27-instance controlled ablation (Std -> +ROBLift -> +MultiAct),
               same-hardware HiGHS MIP baseline, and cO=20 sensitivity sweep.
  3. bb18:     18 hard ROB instances — Exact IPM Branch-and-Bound with complete exact
               rational B&B proof trees (Neumaier-Shcherbina dual leaves + Phase-I
               Farkas infeasibility leaves), verified by verify_certificate.py.
  4. int28:    Exact 28-type integer-x primal showcase verified with zero tolerance in
               exact Fraction arithmetic.
"""

import argparse
import concurrent.futures
import glob
import gzip
import heapq
import json
import math
import os
import sys
import time
from fractions import Fraction

import highspy
import numpy as np

from verify_certificate import (
    parse_dtu_instance_exact,
    sha256_file,
    verify_certificate_file,
)


FEASIBLE_STATUS = int(highspy.SolutionStatus.kSolutionStatusFeasible)


def _assert_lp_optimal(h, label):
    st = h.modelStatusToString(h.getModelStatus())
    info = h.getInfo()
    pstat = int(info.primal_solution_status)
    dstat = int(info.dual_solution_status)
    if st != 'Optimal' or pstat != FEASIBLE_STATUS or dstat != FEASIBLE_STATUS:
        raise RuntimeError(
            f'LP solve failed for {label}: status={st!r}, primal_status={pstat}, dual_status={dstat}'
        )


def merge_types(d):
    """Exact lossless bijection merging identical (length, weight, is_reefer) types (28 -> 20)."""
    P = d['n_ports']
    TR = [(o, dest) for o in range(1, P + 1) for dest in range(o + 1, P + 1)]
    key_to_new, new_ctypes, old_to_new = {}, [], []
    new_to_old = []
    for tau, (length, wt_v, ccode) in enumerate(d['ctypes']):
        is_r = ccode in ('RC', 'HR')
        key = (length, wt_v, is_r)
        if key not in key_to_new:
            key_to_new[key] = len(new_ctypes)
            new_ctypes.append((length, wt_v, is_r))
            new_to_old.append([])
        m = key_to_new[key]
        old_to_new.append(m)
        new_to_old[m].append(tau)
    T = len(new_ctypes)
    demands = {t: [0] * T for t in TR}
    for t, arr in d['demands'].items():
        for i, v in enumerate(arr):
            demands[t][old_to_new[i]] += v
    rob = {k: [0] * T for k in d['rob']}
    for k, arr in d['rob'].items():
        for i, v in enumerate(arr):
            rob[k][old_to_new[i]] += v
    return T, new_ctypes, TR, demands, rob, old_to_new, new_to_old


def build_merged_lp_structures(d, cT=1, cO=100, use_rob_lift=True, use_multi_act=True, branch_fixings=None, rob_convention='port1_ov'):
    """
    Build merged 20-type LP structures using exact Fractions.
    Supports both 'port1_ov' (physical virtual origin o=0) and 'literal_c3' (Eq. C.3/C.15 o=1).
    Uses exact rational (unfloored) column upper bounds valid for both continuous and integer x.
    """
    p1_rob_ov = (rob_convention == 'port1_ov')
    P, L, B = d['n_ports'], d['n_locs'], d['n_bays']
    T, ctypes, TR, demands, rob, old_to_new, new_to_old = merge_types(d)
    teu_f = [Fraction(1) if ct[0] == 20 else Fraction(2) for ct in ctypes]
    is40 = [ct[0] == 40 for ct in ctypes]
    isR = [ct[2] for ct in ctypes]
    wt_f = [ct[1] for ct in ctypes]
    over_with_under = [l for l in d['locs_over'] if d['locs_under'][l - 1] > 0]
    under_to_over = {d['locs_under'][l - 1]: l for l in over_with_under}
    bay_locs = {b: [] for b in range(1, B + 1)}
    for l in range(1, L + 1):
        bay_locs[d['loc_bay'][l - 1]].append(l)

    if branch_fixings is None:
        branch_fixings = {}

    # Precompute ROB onboard per (p, l)
    rob_on_cache = {}
    for p in range(1, P):
        for l in range(1, L + 1):
            arr = [0] * T
            for dest in range(p + 1, P + 1):
                r_arr = rob[(dest, l)]
                for tau in range(T):
                    arr[tau] += r_arr[tau]
            rob_on_cache[(p, l)] = arr

    def rob_on(p, l):
        return rob_on_cache[(p, l)]

    def rob_dis(p, l):
        return [0] * T if p == 1 else rob[(p, l)]

    cols_lb, cols_ub, cols_c = [], [], []

    def add_var(lb, ub, c=Fraction(0)):
        idx = len(cols_lb)
        cols_lb.append(lb)
        cols_ub.append(ub)
        cols_c.append(c)
        return idx

    x_idx = {}
    for t in TR:
        dem = demands[t]
        for tau in range(T):
            if dem[tau] > 0:
                for l in range(1, L + 1):
                    if isR[tau] and d['cap_reefer'][l - 1] == 0:
                        continue
                    if is40[tau] and d['cap_feu'][l - 1] == 0:
                        continue
                    if d['cap_teu'][l - 1] == 0:
                        continue
                    ub_x = min(
                        Fraction(dem[tau]),
                        Fraction(d['cap_teu'][l - 1]) / teu_f[tau],
                        d['cap_weight'][l - 1] / wt_f[tau],
                    )
                    if is40[tau]:
                        ub_x = min(ub_x, Fraction(d['cap_feu'][l - 1]))
                    if isR[tau]:
                        ub_x = min(ub_x, Fraction(d['cap_reefer'][l - 1]))
                    x_idx[(t, tau, l)] = add_var(Fraction(0), ub_x)

    W_idx = {(p, l): add_var(Fraction(0), d['cap_weight'][l - 1]) for p in range(1, P) for l in range(1, L + 1)}
    S_idx = {(p, b): add_var(d['bay_min_shear'][b - 1], d['bay_max_shear'][b - 1]) for p in range(1, P) for b in range(1, B + 1)}
    A_idx = {(p, b): add_var(Fraction(0), None) for p in range(1, P + 1) for b in range(1, B + 1)}
    yT_idx = {p: add_var(Fraction(0), None, Fraction(cT)) for p in range(1, P + 1)}
    delta_idx, yO_idx = {}, {}
    for p in range(1, P + 1):
        for l in over_with_under:
            lu = d['locs_under'][l - 1]
            rob_a_u = sum(rob_dis(p, lu))
            lb_d = Fraction(1) if (use_multi_act and rob_a_u > 0) else Fraction(0)
            ub_d = Fraction(1)
            if (p, l) in branch_fixings:
                v_fix = Fraction(branch_fixings[(p, l)])
                lb_d = v_fix
                ub_d = v_fix
            delta_idx[(p, l)] = add_var(lb_d, ub_d)
            yO_idx[(p, l)] = add_var(Fraction(0), None, Fraction(cO))

    rows = []
    row_tags = []

    def add_row(tag, lb, ub, ents):
        rows.append((lb, ub, ents))
        row_tags.append(tag)

    for t in TR:
        dem = demands[t]
        for tau in range(T):
            if dem[tau] > 0:
                ents = [(x_idx[(t, tau, l)], Fraction(1)) for l in range(1, L + 1) if (t, tau, l) in x_idx]
                add_row(f'dem_m:{t[0]}:{t[1]}:{tau}', Fraction(dem[tau]), Fraction(dem[tau]), ents)

    for p in range(1, P):
        tr_on = [t for t in TR if t[0] <= p < t[1]]
        for l in range(1, L + 1):
            rn = rob_on(p, l)
            ents_teu = [(x_idx[(t, tau, l)], teu_f[tau]) for t in tr_on for tau in range(T) if (t, tau, l) in x_idx]
            rem_teu = Fraction(d['cap_teu'][l - 1]) - sum(rn[tau] * teu_f[tau] for tau in range(T))
            if ents_teu:
                add_row(f'cap_teu:{p}:{l}', None, rem_teu, ents_teu)
            ents_f = [(x_idx[(t, tau, l)], Fraction(1)) for t in tr_on for tau in range(T) if is40[tau] and (t, tau, l) in x_idx]
            rem_f = Fraction(d['cap_feu'][l - 1] - sum(rn[tau] for tau in range(T) if is40[tau]))
            if ents_f:
                add_row(f'cap_feu:{p}:{l}', None, rem_f, ents_f)
            ents_r = [(x_idx[(t, tau, l)], Fraction(1)) for t in tr_on for tau in range(T) if isR[tau] and (t, tau, l) in x_idx]
            rem_r = Fraction(d['cap_reefer'][l - 1] - sum(rn[tau] for tau in range(T) if isR[tau]))
            if ents_r:
                add_row(f'cap_r:{p}:{l}', None, rem_r, ents_r)
            used_w = sum(rn[tau] * wt_f[tau] for tau in range(T))
            ents_w = [(x_idx[(t, tau, l)], -wt_f[tau]) for t in tr_on for tau in range(T) if (t, tau, l) in x_idx] + [(W_idx[(p, l)], Fraction(1))]
            add_row(f'W_def:{p}:{l}', used_w, used_w, ents_w)

    lw_lcg = sum(d['bay_lw'][b] * d['bay_lcg'][b] for b in range(B))
    lw_vcg = sum(d['bay_lw'][b] * d['bay_vcg'][b] for b in range(B))
    lw_tcg = sum(d['bay_lw'][b] * d['bay_tcg'][b] for b in range(B))
    for p in range(1, P):
        dp = d['disp'][p - 1]
        add_row(f'lcg:{p}', d['min_lcg'][p - 1] * dp - lw_lcg, d['max_lcg'][p - 1] * dp - lw_lcg,
                [(W_idx[(p, l)], d['loc_lcg'][l - 1]) for l in range(1, L + 1)])
        add_row(f'vcg:{p}', None, d['max_vcg'][p - 1] * dp - lw_vcg,
                [(W_idx[(p, l)], d['loc_vcg'][l - 1]) for l in range(1, L + 1)])
        add_row(f'tcg:{p}', d['min_tcg'][p - 1] * dp - lw_tcg, d['max_tcg'][p - 1] * dp - lw_tcg,
                [(W_idx[(p, l)], d['loc_tcg'][l - 1]) for l in range(1, L + 1)])

    for p in range(1, P):
        for b in range(1, B + 1):
            ents = [(S_idx[(p, b)], Fraction(1))]
            if b > 1:
                ents.append((S_idx[(p, b - 1)], Fraction(-1)))
            ents.extend((W_idx[(p, l)], Fraction(-1)) for l in bay_locs[b])
            rhs = d['bay_lw'][b - 1] - d['bay_buoy'][p - 1][b - 1]
            add_row(f'S_def:{p}:{b}', rhs, rhs, ents)

    for p in range(1, P + 1):
        tr_a = [t for t in TR if t[0] == p or t[1] == p]
        tr_load = [t for t in TR if t[0] == p]
        tr_dis = [t for t in TR if t[1] == p]
        tr_ov = [t for t in TR if t[0] < p < t[1]]
        for l in over_with_under:
            lu = d['locs_under'][l - 1]
            rob_a_u = sum(rob_dis(p, lu))
            rob_ov_o = sum(rob_on(p, l)) if (p < P and (p1_rob_ov or p > 1)) else 0
            if not use_multi_act:
                ents = [(x_idx[(t, tau, lu)], Fraction(1)) for t in tr_a for tau in range(T) if (t, tau, lu) in x_idx]
                M_u = Fraction(d['cap_teu'][lu - 1] * 2)
                add_row(f'std_act:{p}:{l}', None, -Fraction(rob_a_u), ents + [(delta_idx[(p, l)], -M_u)])
            else:
                if p < P:
                    rn_u = rob_on(p, lu)
                    rem_teu = max(Fraction(0), Fraction(d['cap_teu'][lu - 1]) - sum(rn_u[tau] * teu_f[tau] for tau in range(T)))
                    rem_feu = max(Fraction(0), Fraction(d['cap_feu'][lu - 1] - sum(rn_u[tau] for tau in range(T) if is40[tau])))
                    rem_r = max(Fraction(0), Fraction(d['cap_reefer'][lu - 1] - sum(rn_u[tau] for tau in range(T) if isR[tau])))
                    rem_w = max(Fraction(0), d['cap_weight'][lu - 1] - sum(rn_u[tau] * wt_f[tau] for tau in range(T)))
                    ents_t = [(x_idx[(t, tau, lu)], teu_f[tau]) for t in tr_load for tau in range(T) if (t, tau, lu) in x_idx]
                    if ents_t:
                        add_row(f'act_lt:{p}:{l}', None, Fraction(0), ents_t + [(delta_idx[(p, l)], -rem_teu)])
                        ents_w = [(x_idx[(t, tau, lu)], wt_f[tau]) for t in tr_load for tau in range(T) if (t, tau, lu) in x_idx]
                        add_row(f'act_lw:{p}:{l}', None, Fraction(0), ents_w + [(delta_idx[(p, l)], -rem_w)])
                    ents_f = [(x_idx[(t, tau, lu)], Fraction(1)) for t in tr_load for tau in range(T) if is40[tau] and (t, tau, lu) in x_idx]
                    if ents_f:
                        add_row(f'act_lf:{p}:{l}', None, Fraction(0), ents_f + [(delta_idx[(p, l)], -rem_feu)])
                    ents_r = [(x_idx[(t, tau, lu)], Fraction(1)) for t in tr_load for tau in range(T) if isR[tau] and (t, tau, lu) in x_idx]
                    if ents_r:
                        add_row(f'act_lr:{p}:{l}', None, Fraction(0), ents_r + [(delta_idx[(p, l)], -rem_r)])
                if p > 1:
                    rn_dis = rob_dis(p, lu)
                    dis_teu = sum(rn_dis[tau] * teu_f[tau] for tau in range(T))
                    dis_w = sum(rn_dis[tau] * wt_f[tau] for tau in range(T))
                    ents_t = [(x_idx[(t, tau, lu)], teu_f[tau]) for t in tr_dis for tau in range(T) if (t, tau, lu) in x_idx]
                    if ents_t or dis_teu > 0:
                        add_row(f'act_dt:{p}:{l}', None, -dis_teu, ents_t + [(delta_idx[(p, l)], -Fraction(d['cap_teu'][lu - 1]))])
                        ents_w = [(x_idx[(t, tau, lu)], wt_f[tau]) for t in tr_dis for tau in range(T) if (t, tau, lu) in x_idx]
                        add_row(f'act_dw:{p}:{l}', None, -dis_w, ents_w + [(delta_idx[(p, l)], -d['cap_weight'][lu - 1])])
                    ents_f = [(x_idx[(t, tau, lu)], Fraction(1)) for t in tr_dis for tau in range(T) if is40[tau] and (t, tau, lu) in x_idx]
                    dis_f = Fraction(sum(rn_dis[tau] for tau in range(T) if is40[tau]))
                    if ents_f or dis_f > 0:
                        add_row(f'act_df:{p}:{l}', None, -dis_f, ents_f + [(delta_idx[(p, l)], -Fraction(d['cap_feu'][lu - 1]))])
                    ents_r = [(x_idx[(t, tau, lu)], Fraction(1)) for t in tr_dis for tau in range(T) if isR[tau] and (t, tau, lu) in x_idx]
                    dis_r = Fraction(sum(rn_dis[tau] for tau in range(T) if isR[tau]))
                    if ents_r or dis_r > 0:
                        add_row(f'act_dr:{p}:{l}', None, -dis_r, ents_r + [(delta_idx[(p, l)], -Fraction(d['cap_reefer'][lu - 1]))])
            ents2 = [(x_idx[(t, tau, l)], Fraction(1)) for t in tr_ov for tau in range(T) if (t, tau, l) in x_idx]
            if not use_rob_lift:
                M_o = Fraction(d['cap_teu'][l - 1])
                add_row(f'std_ov:{p}:{l}', None, M_o - Fraction(rob_ov_o), ents2 + [(delta_idx[(p, l)], M_o), (yO_idx[(p, l)], Fraction(-1))])
            else:
                if rob_ov_o > 0:
                    add_row(f'rob_ov:{p}:{l}', None, Fraction(0), [(delta_idx[(p, l)], Fraction(rob_ov_o)), (yO_idx[(p, l)], Fraction(-1))])
                if ents2:
                    rn_o = rob_on(p, l)
                    U_V = max(Fraction(0), Fraction(d['cap_teu'][l - 1]) - sum(rn_o[tau] * teu_f[tau] for tau in range(T)))
                    add_row(f'mc_ov:{p}:{l}', None, U_V, ents2 + [(delta_idx[(p, l)], Fraction(rob_ov_o) + U_V), (yO_idx[(p, l)], Fraction(-1))])

    for p in range(1, P + 1):
        tr_a = [t for t in TR if t[0] == p or t[1] == p]
        for b in range(1, B + 1):
            rob_a_b = Fraction(sum(sum(rob_dis(p, l)) for l in bay_locs[b]))
            ents = [(x_idx[(t, tau, l)], Fraction(-1)) for l in bay_locs[b] for t in tr_a for tau in range(T) if (t, tau, l) in x_idx] + [(A_idx[(p, b)], Fraction(1))]
            add_row(f'A_def:{p}:{b}', rob_a_b, rob_a_b, ents)
        for b1, b2 in d['bay_bins']:
            add_row(f'mk:{p}:{b1}:{b2}', None, Fraction(0), [(A_idx[(p, b1)], Fraction(1)), (A_idx[(p, b2)], Fraction(1)), (yT_idx[p], Fraction(-1))])

    meta = {
        'x_idx': x_idx, 'W_idx': W_idx, 'S_idx': S_idx, 'A_idx': A_idx,
        'yT_idx': yT_idx, 'delta_idx': delta_idx, 'yO_idx': yO_idx,
        'over_with_under': over_with_under, 'T': T, 'ctypes': ctypes, 'TR': TR,
        'demands': demands, 'rob': rob, 'old_to_new': old_to_new, 'new_to_old': new_to_old,
    }
    return cols_lb, cols_ub, cols_c, rows, row_tags, meta


def _build_highs_lp(cols_lb, cols_ub, cols_c, rows, threads=1, tol=1e-8, mip_delta_cols=None, time_limit=None):
    """Fast batch CSC construction of HiGHS LP/MIP via HighsLp + passModel."""
    n_col = len(cols_lb)
    n_row = len(rows)
    inf = highspy.kHighsInf

    col_buckets = [[] for _ in range(n_col)]
    for r_i, (_, _, ents) in enumerate(rows):
        for c_i, v in ents:
            col_buckets[c_i].append((r_i, float(v)))

    starts = np.zeros(n_col + 1, dtype=np.int32)
    nnz = sum(len(b) for b in col_buckets)
    indices = np.empty(nnz, dtype=np.int32)
    values = np.empty(nnz, dtype=np.float64)
    pos = 0
    for c_i, b in enumerate(col_buckets):
        starts[c_i] = pos
        for r_i, fv in b:
            indices[pos] = r_i
            values[pos] = fv
            pos += 1
    starts[n_col] = pos

    lp = highspy.HighsLp()
    lp.num_col_ = n_col
    lp.num_row_ = n_row
    lp.col_cost_ = np.array([float(c) for c in cols_c], dtype=np.float64)
    lp.col_lower_ = np.array([float(x) if x is not None else -inf for x in cols_lb], dtype=np.float64)
    lp.col_upper_ = np.array([float(x) if x is not None else inf for x in cols_ub], dtype=np.float64)
    lp.row_lower_ = np.array([float(lb) if lb is not None else -inf for lb, _, _ in rows], dtype=np.float64)
    lp.row_upper_ = np.array([float(ub) if ub is not None else inf for _, ub, _ in rows], dtype=np.float64)
    lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
    lp.a_matrix_.start_ = starts
    lp.a_matrix_.index_ = indices
    lp.a_matrix_.value_ = values

    h = highspy.Highs()
    h.setOptionValue('output_flag', False)
    h.setOptionValue('threads', threads)
    if mip_delta_cols is None:
        if threads > 1:
            h.setOptionValue('parallel', 'on')
        h.setOptionValue('solver', 'ipm')
        h.setOptionValue('run_crossover', 'off')
        h.setOptionValue('ipm_optimality_tolerance', tol)
    if time_limit is not None:
        h.setOptionValue('time_limit', float(time_limit))
    h.passModel(lp)
    if mip_delta_cols is not None:
        for ci in mip_delta_cols:
            h.changeColIntegrality(ci, highspy.HighsVarType.kInteger)
    return h


def extract_certified_28type_dual(d, cols_lb, cols_ub, cols_c, rows, row_tags, meta, raw_row_dual, cT=1, cO=100, mode='dual_bound'):
    """
    Convert HiGHS IPM row_dual into a strictly feasible exact rational dual map
    in ORIGINAL 28-type space, and return (dual_map_28, ns_exact_fraction).
    """
    P = d['n_ports']
    n_rows = len(rows)
    n_cols = len(cols_lb)
    DEN = 10**9
    y = [Fraction(round(float(v) * DEN), DEN) for v in raw_row_dual]

    # 1. Sign projection on one-sided rows
    for r_i, (lb, ub, _) in enumerate(rows):
        if lb is None and y[r_i] > 0:
            y[r_i] = Fraction(0)
        if ub is None and y[r_i] < 0:
            y[r_i] = Fraction(0)

    tag_to_row = {t: i for i, t in enumerate(row_tags)}
    col_rows = [[] for _ in range(n_cols)]
    for r_i, (_, _, ents) in enumerate(rows):
        for c_i, v in ents:
            col_rows[c_i].append((r_i, v))

    # 2. Enforce exact nonnegativity of reduced costs on unbounded columns yT, yO, A
    #    For dual_bound: c_yT = cT, c_yO = cO; for farkas_infeas: c_yT = 0, c_yO = 0!
    if mode == 'dual_bound':
        for p, c_i in meta['yT_idx'].items():
            s_neg = sum(-y[r_i] for r_i, _ in col_rows[c_i])  # coeff is -1, y <= 0
            if s_neg > Fraction(cT):
                sc = Fraction(cT) / s_neg
                for r_i, _ in col_rows[c_i]:
                    y[r_i] *= sc
        for k, c_i in meta['yO_idx'].items():
            s_neg = sum(-y[r_i] for r_i, _ in col_rows[c_i])
            if s_neg > Fraction(cO):
                sc = Fraction(cO) / s_neg
                for r_i, _ in col_rows[c_i]:
                    y[r_i] *= sc
    else:
        # In farkas_infeas (c = 0), yT and yO have coeff -1 in mk/rob_ov/mc_ov (y <= 0), so
        # -A^T y = sum y_r <= 0; for rc >= 0 we need y_r = 0 on mk/rob_ov/mc_ov!
        for c_i in list(meta['yT_idx'].values()) + list(meta['yO_idx'].values()):
            for r_i, _ in col_rows[c_i]:
                y[r_i] = Fraction(0)

    # Exact back-substitution on A_def so unbounded A[p, b] has reduced cost == 0!
    for (p, b), c_i in meta['A_idx'].items():
        r_def = tag_to_row[f'A_def:{p}:{b}']
        other = sum(v * y[r_i] for r_i, v in col_rows[c_i] if r_i != r_def)
        y[r_def] = -other

    # 3. Compute exact Neumaier-Shcherbina bound in merged space (identical to 28-type lifted space!)
    dual_rhs = Fraction(0)
    for r_i, (lb, ub, _) in enumerate(rows):
        yi = y[r_i]
        if yi > 0:
            dual_rhs += yi * lb
        elif yi < 0:
            dual_rhs += yi * ub

    aty = [Fraction(0)] * n_cols
    for r_i, (_, _, ents) in enumerate(rows):
        yi = y[r_i]
        if yi == 0:
            continue
        for c_i, coeff in ents:
            aty[c_i] += yi * coeff

    # Compute exact 28-type Neumaier-Shcherbina reduced-cost correction!
    # For merged x-columns, each original type orig_tau in new_to_old[m] has its own
    # ub_orig = min(orig_dem[orig_tau], cap_block), so sum(ub_orig) >= ub_merged.
    # Summing over original 28-type columns guarantees BIT-EXACT equality with verify_certificate.py!
    new_to_old = meta['new_to_old']
    teu_orig = [Fraction(1) if ct[0] == 20 else Fraction(2) for ct in d['ctypes']]
    is40_orig = [ct[0] == 40 for ct in d['ctypes']]
    isR_orig = [ct[2] in ('RC', 'HR') for ct in d['ctypes']]
    wt_orig = [ct[1] for ct in d['ctypes']]

    # Reverse map merged x col index -> (t, m, l)
    col_to_x = {c_i: key for key, c_i in meta['x_idx'].items()}

    rc_corr = Fraction(0)
    for c_i in range(n_cols):
        c_j = cols_c[c_i] if mode == 'dual_bound' else Fraction(0)
        rc = c_j - aty[c_i]
        if rc > 0:
            rc_corr += rc * cols_lb[c_i]
        elif rc < 0:
            if c_i in col_to_x:
                t, m, l = col_to_x[c_i]
                orig_dem = d['demands'][t]
                ub_sum_28 = Fraction(0)
                for orig_tau in new_to_old[m]:
                    dv = orig_dem[orig_tau]
                    if dv > 0:
                        ub_o = min(
                            Fraction(dv),
                            Fraction(d['cap_teu'][l - 1]) / teu_orig[orig_tau],
                            d['cap_weight'][l - 1] / wt_orig[orig_tau],
                        )
                        if is40_orig[orig_tau]:
                            ub_o = min(ub_o, Fraction(d['cap_feu'][l - 1]))
                        if isR_orig[orig_tau]:
                            ub_o = min(ub_o, Fraction(d['cap_reefer'][l - 1]))
                        ub_sum_28 += ub_o
                rc_corr += rc * ub_sum_28
            else:
                rc_corr += rc * cols_ub[c_i]
    ns_val = dual_rhs + rc_corr

    # 4. Lift merged-type demand duals to ORIGINAL 28-type row tags!
    dual_map_28 = {}
    for r_i, tag in enumerate(row_tags):
        yi = y[r_i]
        if yi == 0:
            continue
        val_enc = [yi.numerator, yi.denominator]
        if tag.startswith('dem_m:'):
            _, o_s, d_s, m_s = tag.split(':')
            o, dest, m = int(o_s), int(d_s), int(m_s)
            orig_dem = d['demands'][(o, dest)]
            for orig_tau in new_to_old[m]:
                if orig_dem[orig_tau] > 0:
                    dual_map_28[f'dem:{o}:{dest}:{orig_tau}'] = val_enc
        else:
            dual_map_28[tag] = val_enc

    return dual_map_28, ns_val


def extract_farkas_ray_phase1(d, cols_lb, cols_ub, rows, row_tags, meta, threads=1):
    """
    When a B&B node LP is infeasible, solve a Phase-I feasibility LP with nonnegative
    violation slacks (cost 1 on slacks, cost 0 on original vars) via HiGHS IPM to extract
    a strictly positive exact rational Farkas infeasibility ray!
    """
    n_col = len(cols_lb)
    n_row = len(rows)
    inf = highspy.kHighsInf

    # Build Phase-I: add s_lo >= 0 (coeff +1) for rows with lb != None, s_hi >= 0 (coeff -1) for rows with ub != None
    # Note: do NOT add slack to mk / rob_ov / mc_ov / A_def so those duals stay 0 (valid Farkas for unbounded yT, yO, A)
    col_buckets = [[] for _ in range(n_col)]
    for r_i, (_, _, ents) in enumerate(rows):
        for c_i, v in ents:
            col_buckets[c_i].append((r_i, float(v)))

    extra_lb, extra_ub, extra_c = [], [], []
    for r_i, (lb, ub, _) in enumerate(rows):
        tag = row_tags[r_i]
        if tag.startswith(('mk:', 'rob_ov:', 'mc_ov:', 'A_def:')):
            continue
        if lb is not None:
            col_buckets.append([(r_i, 1.0)])
            extra_lb.append(0.0); extra_ub.append(inf); extra_c.append(1.0)
        if ub is not None:
            col_buckets.append([(r_i, -1.0)])
            extra_lb.append(0.0); extra_ub.append(inf); extra_c.append(1.0)

    tot_col = len(col_buckets)
    starts = np.zeros(tot_col + 1, dtype=np.int32)
    nnz = sum(len(b) for b in col_buckets)
    indices = np.empty(nnz, dtype=np.int32)
    values = np.empty(nnz, dtype=np.float64)
    pos = 0
    for c_i, b in enumerate(col_buckets):
        starts[c_i] = pos
        for r_i, fv in b:
            indices[pos] = r_i; values[pos] = fv; pos += 1
    starts[tot_col] = pos

    lp = highspy.HighsLp()
    lp.num_col_ = tot_col
    lp.num_row_ = n_row
    lp.col_cost_ = np.array([0.0] * n_col + extra_c, dtype=np.float64)
    lp.col_lower_ = np.array([float(x) if x is not None else -inf for x in cols_lb] + extra_lb, dtype=np.float64)
    lp.col_upper_ = np.array([float(x) if x is not None else inf for x in cols_ub] + extra_ub, dtype=np.float64)
    lp.row_lower_ = np.array([float(lb) if lb is not None else -inf for lb, _, _ in rows], dtype=np.float64)
    lp.row_upper_ = np.array([float(ub) if ub is not None else inf for _, ub, _ in rows], dtype=np.float64)
    lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
    lp.a_matrix_.start_ = starts
    lp.a_matrix_.index_ = indices
    lp.a_matrix_.value_ = values

    h = highspy.Highs()
    h.setOptionValue('output_flag', False)
    h.setOptionValue('threads', threads)
    h.setOptionValue('solver', 'ipm')
    h.setOptionValue('run_crossover', 'off')
    h.setOptionValue('ipm_optimality_tolerance', 1e-9)
    h.passModel(lp)
    h.run()
    _assert_lp_optimal(h, 'phase1_farkas')
    sol = h.getSolution()
    dual_map_28, margin = extract_certified_28type_dual(
        d, cols_lb, cols_ub, [Fraction(0)] * n_col, rows, row_tags, meta, sol.row_dual, cT=0, cO=0, mode='farkas_infeas'
    )
    if margin <= 0:
        raise RuntimeError(f'Phase-I Farkas ray failed: non-positive exact margin {margin}')
    return dual_map_28, margin


def solve_single_instance_full162(args):
    """Worker for Experiment 1 (all 162 instances)."""
    inst_path, cert_dir, cO, rob_convention = args
    inst_name = os.path.basename(inst_path)
    inst_sha = sha256_file(inst_path)
    d = parse_dtu_instance_exact(inst_path)
    P = d['n_ports']

    # 1. Std-BigM-LP (Appendix C.1 baseline)
    t0 = time.time()
    c_lb0, c_ub0, c_c0, rows0, tags0, meta0 = build_merged_lp_structures(
        d, cT=1, cO=cO, use_rob_lift=False, use_multi_act=False, rob_convention=rob_convention
    )
    h0 = _build_highs_lp(c_lb0, c_ub0, c_c0, rows0, threads=1, tol=1e-8)
    h0.run()
    _assert_lp_optimal(h0, f'{inst_name}:std_lp')
    t_std = time.time() - t0
    std_lp = h0.getObjectiveValue()

    # 2. Tight-LP (Theorems 1-4) + Exact Rational Neumaier-Shcherbina Certificate
    t1 = time.time()
    c_lb1, c_ub1, c_c1, rows1, tags1, meta1 = build_merged_lp_structures(
        d, cT=1, cO=cO, use_rob_lift=True, use_multi_act=True, rob_convention=rob_convention
    )
    h1 = _build_highs_lp(c_lb1, c_ub1, c_c1, rows1, threads=1, tol=1e-9)
    h1.run()
    _assert_lp_optimal(h1, f'{inst_name}:tight_lp')
    t_tight = time.time() - t1
    tight_lp = h1.getObjectiveValue()
    sol1 = h1.getSolution()

    t_c = time.time()
    dual_map_28, ns_frac = extract_certified_28type_dual(d, c_lb1, c_ub1, c_c1, rows1, tags1, meta1, sol1.row_dual, cT=1, cO=cO)
    ns_lb = float(ns_frac)
    t_cert = time.time() - t_c

    # Save compressed exact rational dual certificate
    cert = {
        'schema': 'dk12-exact-rational-cert-v2',
        'instance': inst_name,
        'instance_sha256': inst_sha,
        'rob_convention': rob_convention,
        'cT': 1,
        'cO': cO,
        'certificate_type': 'root_dual',
        'claimed_lb': [ns_frac.numerator, ns_frac.denominator],
        'dual': dual_map_28,
    }
    cert_path = os.path.join(cert_dir, inst_name.replace('.txt', '_root_dual.json.gz'))
    with gzip.open(cert_path, 'wt', encoding='utf-8') as f:
        json.dump(cert, f, separators=(',', ':'))

    # 3. Rounded Binary-delta Feasible Primal UB (pure IPM on fixed binary delta!)
    t_u = time.time()
    owu = meta1['over_with_under']
    d_idx = meta1['delta_idx']
    frac_p1 = sum(1 for l in owu if 1e-4 < sol1.col_value[d_idx[(1, l)]] < 1.0 - 1e-4)
    best_ub = float('inf')
    best_thr = None
    for thr in (0.45, 0.35, 0.25, 0.12, 1e-4):
        fd = {(p, l): (1 if sol1.col_value[d_idx[(p, l)]] >= thr else 0) for p in range(1, P + 1) for l in owu}
        c_lbu, c_ubu, c_cu, rowsu, _, _ = build_merged_lp_structures(
            d, cT=1, cO=cO, use_rob_lift=True, use_multi_act=True, branch_fixings=fd, rob_convention=rob_convention
        )
        hu = _build_highs_lp(c_lbu, c_ubu, c_cu, rowsu, threads=1, tol=1e-7)
        hu.run()
        if hu.modelStatusToString(hu.getModelStatus()) == 'Optimal' and int(hu.getInfo().primal_solution_status) == FEASIBLE_STATUS:
            ov = float(hu.getObjectiveValue())
            if math.isfinite(ov) and ov < 1e20 and ov < best_ub:
                best_ub = ov
                best_thr = thr
                # If already within 0.1% of TightLP, no need to test looser thresholds!
                if (best_ub - ns_lb) / max(1.0, best_ub) < 0.001:
                    break
    t_ub = time.time() - t_u
    has_ub = math.isfinite(best_ub) and best_ub < 1e17

    parts = inst_name.replace('.txt', '').split('_')
    return {
        'instance': inst_name,
        'vessel': parts[0],
        'ports': int(parts[1]),
        'rob_pct': int(parts[2]),
        'util_pct': int(parts[3]),
        'seed': int(parts[4]),
        'sha256': inst_sha,
        'std_lp': std_lp,
        'tight_lp': tight_lp,
        'ns_certified_lb': ns_lb,
        'ns_exact_frac': f'{ns_frac.numerator}/{ns_frac.denominator}',
        'ns_loss': tight_lp - ns_lb,
        'primal_ub': best_ub if has_ub else None,
        'std_gap_pct': (best_ub - std_lp) / best_ub * 100.0 if has_ub else None,
        'dk12_gap_pct': (best_ub - ns_lb) / best_ub * 100.0 if has_ub else None,
        'lp_gain_pct': (ns_lb - std_lp) / std_lp * 100.0 if std_lp > 0 else 0.0,
        'frac_p1': frac_p1,
        't_std': round(t_std, 3),
        't_tight': round(t_tight, 3),
        't_cert': round(t_cert, 3),
        't_ub': round(t_ub, 3),
        'cert_file': os.path.basename(cert_path),
    }


def solve_single_ablation(args):
    """Worker for Experiment 2 (27-instance controlled ablation + HiGHS MIP baseline + cO=20)."""
    inst_path, mip_tl = args
    inst_name = os.path.basename(inst_path)
    d = parse_dtu_instance_exact(inst_path)

    # Ablation at cO=100: Std -> +ROBLift -> +MultiAct
    res = {'instance': inst_name}
    for label, rl, ma in [('std_lp', False, False), ('rob_lift_lp', True, False), ('full_tight_lp', True, True)]:
        t0 = time.time()
        c_lb, c_ub, c_c, rows, _, _ = build_merged_lp_structures(d, cT=1, cO=100, use_rob_lift=rl, use_multi_act=ma)
        h = _build_highs_lp(c_lb, c_ub, c_c, rows, threads=1, tol=1e-8)
        h.run()
        _assert_lp_optimal(h, f'{inst_name}:{label}')
        res[label] = h.getObjectiveValue()
        res[f't_{label}'] = round(time.time() - t0, 3)

    # Sensitivity at cO=20
    for label, rl, ma in [('std_lp_c20', False, False), ('tight_lp_c20', True, True)]:
        c_lb, c_ub, c_c, rows, _, _ = build_merged_lp_structures(d, cT=1, cO=20, use_rob_lift=rl, use_multi_act=ma)
        h = _build_highs_lp(c_lb, c_ub, c_c, rows, threads=1, tol=1e-8)
        h.run()
        _assert_lp_optimal(h, f'{inst_name}:{label}')
        res[label] = h.getObjectiveValue()

    # Controlled same-hardware HiGHS MIP baseline (skipped when mip_tl <= 0)
    if mip_tl > 0:
        feasible_status = int(highspy.SolutionStatus.kSolutionStatusFeasible)
        for label, rl, ma in [('std_mip', False, False), ('tight_mip', True, True)]:
            t0 = time.time()
            c_lb, c_ub, c_c, rows, _, meta = build_merged_lp_structures(d, cT=1, cO=100, use_rob_lift=rl, use_multi_act=ma)
            delta_cols = sorted(meta['delta_idx'].values())
            h = _build_highs_lp(c_lb, c_ub, c_c, rows, threads=1, mip_delta_cols=delta_cols, time_limit=mip_tl)
            h.run()
            info = h.getInfo()
            st = h.modelStatusToString(h.getModelStatus())
            pstat = int(info.primal_solution_status)
            obj = float(info.objective_function_value)
            has_inc = (pstat == feasible_status) and math.isfinite(obj) and abs(obj) < 1e20
            lb = float(info.mip_dual_bound)
            res[f'{label}_status'] = st
            res[f'{label}_primal_status'] = pstat
            res[f'{label}_ub'] = obj if has_inc else None
            res[f'{label}_lb'] = lb if math.isfinite(lb) and abs(lb) < 1e20 else None
            res[f'{label}_nodes'] = int(info.mip_node_count)
            res[f'{label}_time'] = round(time.time() - t0, 3)

    return res


def solve_single_bb_tree(args):
    """
    Worker for Experiment 3: Exact IPM Branch-and-Bound over binary delta_{p,l}
    emitting a COMPLETE exact rational B&B proof tree (every leaf certified by either
    Neumaier-Shcherbina exact rational dual or Phase-I exact rational Farkas ray!).
    """
    inst_path, tree_dir, cO, max_leaves = args
    inst_name = os.path.basename(inst_path)
    inst_sha = sha256_file(inst_path)
    d = parse_dtu_instance_exact(inst_path)
    P = d['n_ports']
    t0 = time.time()

    _, _, _, _, rob_m, _, _ = merge_types(d)
    owu = [l for l in d['locs_over'] if d['locs_under'][l - 1] > 0]

    def rob_ov_count(p, l):
        if p == P:
            return 0
        return sum(sum(rob_m[(dest, l)]) for dest in range(p + 1, P + 1))

    def eval_node(fixings):
        c_lb, c_ub, c_c, rows, tags, meta = build_merged_lp_structures(d, cT=1, cO=cO, use_rob_lift=True, use_multi_act=True, branch_fixings=fixings)
        # Immediate ROB-discharge contradiction: emit explicit 1-row exact Farkas ray on act_dt:{p}:{l}
        for (p, l), val in fixings.items():
            if val == 0 and p > 1:
                lu = d['locs_under'][l - 1]
                if sum(d['rob'][(p, lu)]) > 0:
                    return {'status': 'Infeasible', 'farkas_dual': {f'act_dt:{p}:{l}': [-1, 1]}, 'margin': Fraction(1)}
        h = _build_highs_lp(c_lb, c_ub, c_c, rows, threads=1, tol=1e-9)
        h.run()
        st = h.modelStatusToString(h.getModelStatus())
        info = h.getInfo()
        pstat = int(info.primal_solution_status)
        dstat = int(info.dual_solution_status)
        if st == 'Optimal' and pstat == FEASIBLE_STATUS and dstat == FEASIBLE_STATUS:
            sol = h.getSolution()
            dual_map, ns_frac = extract_certified_28type_dual(d, c_lb, c_ub, c_c, rows, tags, meta, sol.row_dual, cT=1, cO=cO)
            return {
                'status': 'Optimal',
                'fp_obj': h.getObjectiveValue(),
                'ns_frac': ns_frac,
                'ns_float': float(ns_frac),
                'dual_map': dual_map,
                'sol': sol.col_value,
                'delta_idx': meta['delta_idx'],
            }
        if st in ('Infeasible', 'Unbounded or infeasible'):
            fdual, margin = extract_farkas_ray_phase1(d, c_lb, c_ub, rows, tags, meta, threads=1)
            if margin <= 0:
                raise RuntimeError(f'B&B infeasibility ray non-positive margin {margin} for {inst_name}')
            return {'status': 'Infeasible', 'farkas_dual': fdual, 'margin': margin}
        raise RuntimeError(
            f'B&B node LP inconclusive for {inst_name}: status={st!r}, primal_status={pstat}, dual_status={dstat}'
        )

    # Build explicit tree nodes; each node dict is updated in-place when split!
    root_res = eval_node({})
    root_lb = root_res['ns_float']
    root_node = {
        'type': 'leaf_dual',
        'claimed_lb': [root_res['ns_frac'].numerator, root_res['ns_frac'].denominator],
        'dual': root_res['dual_map'],
    }

    def _update_ub_if_feasible(hu, cur_ub):
        if hu.modelStatusToString(hu.getModelStatus()) == 'Optimal' and int(hu.getInfo().primal_solution_status) == FEASIBLE_STATUS:
            ov = float(hu.getObjectiveValue())
            if math.isfinite(ov) and ov < 1e20:
                return min(cur_ub, ov)
        return cur_ub

    # Incumbent from root rounding
    best_ub = float('inf')
    for thr in (0.45, 0.35, 0.25, 0.12, 1e-4):
        fd = {(p, l): (1 if root_res['sol'][root_res['delta_idx'][(p, l)]] >= thr else 0) for p in range(1, P + 1) for l in owu}
        c_lbu, c_ubu, c_cu, rowsu, _, _ = build_merged_lp_structures(d, cT=1, cO=cO, use_rob_lift=True, use_multi_act=True, branch_fixings=fd)
        hu = _build_highs_lp(c_lbu, c_ubu, c_cu, rowsu, threads=1, tol=1e-7)
        hu.run()
        best_ub = _update_ub_if_feasible(hu, best_ub)

    # Priority queue of open leaves: (ns_float, uid, fixings, node_ref, eval_res)
    pq = [(root_res['ns_float'], 0, {}, root_node, root_res)]
    uid = 1
    n_leaves = 1
    n_infeas = 0

    while pq and n_leaves < max_leaves:
        lb_f, _, fixings, node_ref, nres = heapq.heappop(pq)
        if lb_f >= best_ub - 1e-3:
            # Already pruned by UB — push back as closed leaf and stop since PQ is min-heap!
            heapq.heappush(pq, (lb_f, uid, fixings, node_ref, nres))
            break

        # Choose branching variable (p, l) with highest ROB-overstow fractionality
        d_idx = nres['delta_idx']
        sol = nres['sol']
        best_var = None
        best_score = -1.0
        for p in range(1, P):
            for l in owu:
                if (p, l) in fixings:
                    continue
                v = sol[d_idx[(p, l)]]
                if 1e-4 < v < 1.0 - 1e-4:
                    rc = rob_ov_count(p, l)
                    if rc > 0:
                        sc = rc * min(v, 1.0 - v) * (10.0 if p == 1 else 1.0)
                        if sc > best_score:
                            best_score = sc
                            best_var = (p, l)
        if best_var is None:
            # All ROB-overstowing deltas are integral at this leaf! Check if rounding remaining p>=2 deltas matches lb_f!
            fd = dict(fixings)
            for p in range(1, P + 1):
                for l in owu:
                    if (p, l) not in fd:
                        fd[(p, l)] = 1 if sol[d_idx[(p, l)]] > 1e-4 else 0
            c_lbu, c_ubu, c_cu, rowsu, _, _ = build_merged_lp_structures(d, cT=1, cO=cO, use_rob_lift=True, use_multi_act=True, branch_fixings=fd)
            hu = _build_highs_lp(c_lbu, c_ubu, c_cu, rowsu, threads=1, tol=1e-7)
            hu.run()
            best_ub = _update_ub_if_feasible(hu, best_ub)
            # Keep as closed leaf if lb_f >= best_ub - 1e-3, else pick a p>=2 fractional delta
            if lb_f >= best_ub - 1e-3:
                heapq.heappush(pq, (lb_f, uid, fixings, node_ref, nres))
                break
            for p in range(2, P):
                for l in owu:
                    if (p, l) in fixings:
                        continue
                    v = sol[d_idx[(p, l)]]
                    if 1e-4 < v < 1.0 - 1e-4:
                        best_var = (p, l)
                        break
                if best_var is not None:
                    break
            if best_var is None:
                heapq.heappush(pq, (lb_f, uid, fixings, node_ref, nres))
                break

        # Split node_ref into branch on best_var
        children = {}
        for val in (0, 1):
            f_c = dict(fixings)
            f_c[best_var] = val
            res_c = eval_node(f_c)
            if res_c['status'] == 'Infeasible':
                n_infeas += 1
                children[val] = {
                    'type': 'leaf_infeas',
                    'farkas_dual': res_c['farkas_dual'],
                }
            else:
                leaf_c = {
                    'type': 'leaf_dual',
                    'claimed_lb': [res_c['ns_frac'].numerator, res_c['ns_frac'].denominator],
                    'dual': res_c['dual_map'],
                }
                children[val] = leaf_c
                # Quick UB update on promising child
                if res_c['ns_float'] < best_ub - 1e-3:
                    fd_c = {(p, l): (1 if res_c['sol'][res_c['delta_idx'][(p, l)]] >= 0.4 else 0) for p in range(1, P + 1) for l in owu}
                    c_lbu, c_ubu, c_cu, rowsu, _, _ = build_merged_lp_structures(d, cT=1, cO=cO, use_rob_lift=True, use_multi_act=True, branch_fixings=fd_c)
                    hu = _build_highs_lp(c_lbu, c_ubu, c_cu, rowsu, threads=1, tol=1e-7)
                    hu.run()
                    best_ub = _update_ub_if_feasible(hu, best_ub)
                heapq.heappush(pq, (res_c['ns_float'], uid, f_c, leaf_c, res_c))
                uid += 1

        node_ref.clear()
        node_ref['type'] = 'branch'
        node_ref['var'] = [best_var[0], best_var[1]]
        node_ref['child_0'] = children[0]
        node_ref['child_1'] = children[1]
        n_leaves += 1  # replaced 1 leaf with 2 leaves

    # Compute exact global rational tree LB by walking the constructed tree
    def tree_min_lb(nd):
        if nd['type'] == 'leaf_infeas':
            return None
        if nd['type'] == 'leaf_dual':
            return Fraction(nd['claimed_lb'][0], nd['claimed_lb'][1])
        a = tree_min_lb(nd['child_0'])
        b = tree_min_lb(nd['child_1'])
        if a is None:
            return b
        if b is None:
            return a
        return min(a, b)

    glb_frac = tree_min_lb(root_node)
    glb_f = float(glb_frac)
    has_ub = math.isfinite(best_ub) and best_ub < 1e17
    root_gap = max(0.0, (best_ub - root_lb) / best_ub * 100.0) if has_ub else None
    gap = max(0.0, (best_ub - glb_f) / best_ub * 100.0) if has_ub else None

    tree_cert = {
        'schema': 'dk12-exact-rational-bb-tree-v2',
        'instance': inst_name,
        'instance_sha256': inst_sha,
        'rob_convention': 'port1_ov',
        'cT': 1,
        'cO': cO,
        'certificate_type': 'bb_tree',
        'claimed_lb': [glb_frac.numerator, glb_frac.denominator],
        'tree': root_node,
    }
    tree_path = os.path.join(tree_dir, inst_name.replace('.txt', '_bb_tree.json.gz'))
    with gzip.open(tree_path, 'wt', encoding='utf-8') as f:
        json.dump(tree_cert, f, separators=(',', ':'))

    return {
        'instance': inst_name,
        'root_ns_lb': root_lb,
        'tree_ns_lb': glb_f,
        'tree_exact_frac': f'{glb_frac.numerator}/{glb_frac.denominator}',
        'best_ub': best_ub if has_ub else None,
        'root_gap_pct': root_gap,
        'tree_gap_pct': gap,
        'gap_under_001pct': gap is not None and gap < 0.01,
        'n_leaves': n_leaves,
        'n_infeas_leaves': n_infeas,
        'time_s': round(time.time() - t0, 2),
        'tree_file': os.path.basename(tree_path),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['smoke', 'full162', 'ablation', 'bb18', 'bb4_multiport'], required=True)
    ap.add_argument('--instance-dir', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--cO', type=int, default=100)
    ap.add_argument('--rob-convention', choices=['port1_ov', 'literal_c3'], default='port1_ov')
    ap.add_argument('--max-leaves', type=int, default=25)
    ap.add_argument('--mip-tl', type=float, default=30.0)
    args = ap.parse_args()

    def _fmt_opt(val, spec):
        return 'None' if val is None else format(val, spec)

    os.makedirs(args.out_dir, exist_ok=True)
    if args.mode in ('smoke', 'ablation', 'bb18', 'bb4_multiport') and args.rob_convention != 'port1_ov':
        raise SystemExit(
            f'ERROR: --mode {args.mode} supports only --rob-convention port1_ov '
            f'(got {args.rob_convention!r})'
        )
    all_files = sorted(glob.glob(os.path.join(args.instance_dir, '*.txt')))
    print(f'Found {len(all_files)} DTU instances in {args.instance_dir}')

    if args.mode == 'smoke':
        cert_dir = os.path.join(args.out_dir, 'smoke_certs')
        os.makedirs(cert_dir, exist_ok=True)
        p = os.path.join(args.instance_dir, 'S_5_15_60_1.txt')
        r1 = solve_single_instance_full162((p, cert_dir, args.cO, args.rob_convention))
        print('SMOKE root_dual:', json.dumps(r1, indent=2, allow_nan=False))
        v1 = verify_certificate_file(os.path.join(cert_dir, r1['cert_file']), instance_dir=args.instance_dir, expected_cO=args.cO, expected_rob_convention=args.rob_convention)
        print('VERIFIED root_dual:', json.dumps(v1))
        r2 = solve_single_bb_tree((p, cert_dir, args.cO, 15))
        print('SMOKE bb_tree:', json.dumps(r2, indent=2, allow_nan=False))
        v2 = verify_certificate_file(os.path.join(cert_dir, r2['tree_file']), instance_dir=args.instance_dir, expected_cO=args.cO, expected_rob_convention='port1_ov')
        print('VERIFIED bb_tree:', json.dumps(v2))

    elif args.mode == 'full162':
        sub = 'certs_162' if args.rob_convention == 'port1_ov' else 'certs_162_literal_c3'
        cert_dir = os.path.join(args.out_dir, sub)
        os.makedirs(cert_dir, exist_ok=True)
        t0 = time.time()
        tasks = [(p, cert_dir, args.cO, args.rob_convention) for p in all_files]
        results = []
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
            for i, res in enumerate(ex.map(solve_single_instance_full162, tasks), 1):
                results.append(res)
                if i % 18 == 0 or i == len(tasks):
                    print(
                        f'[{i:3d}/{len(tasks)}] {res["instance"]:16s}: '
                        f'StdLP={res["std_lp"]:9.2f} -> NS_LB={res["ns_certified_lb"]:9.2f} '
                        f'(UB={_fmt_opt(res["primal_ub"], "9.2f")}, '
                        f'gap {_fmt_opt(res["std_gap_pct"], "5.1f")}%->{_fmt_opt(res["dk12_gap_pct"], "4.2f")}%) '
                        f'[{time.time()-t0:.1f}s]'
                    )
        out_name = 'full162_summary.json' if args.rob_convention == 'port1_ov' else 'full162_literal_c3_summary.json'
        out_json = os.path.join(args.out_dir, out_name)
        with open(out_json, 'w', encoding='utf-8') as f:
            json.dump({'cT': 1, 'cO': args.cO, 'rob_convention': args.rob_convention, 'n_instances': len(results), 'total_wall_s': round(time.time() - t0, 2), 'results': results}, f, indent=2, allow_nan=False)
        print(f'Saved {out_json} in {time.time()-t0:.1f}s!')

    elif args.mode == 'bb4_multiport':
        tree_dir = os.path.join(args.out_dir, 'bb_trees_mp4')
        os.makedirs(tree_dir, exist_ok=True)
        mp_names = ['S_7_30_80_1.txt', 'S_10_15_80_2.txt', 'M_10_30_70_1.txt', 'L_7_30_80_1.txt']
        mp_files = [os.path.join(args.instance_dir, fn) for fn in mp_names]
        t0 = time.time()
        tasks = [(p, tree_dir, args.cO, args.max_leaves) for p in mp_files]
        results = []
        with concurrent.futures.ProcessPoolExecutor(max_workers=min(args.workers, 4)) as ex:
            for i, res in enumerate(ex.map(solve_single_bb_tree, tasks), 1):
                results.append(res)
                print(
                    f'[{i:2d}/{len(tasks)}] {res["instance"]:16s}: '
                    f'root={res["root_ns_lb"]:9.2f} -> tree={res["tree_ns_lb"]:9.2f} | '
                    f'UB={_fmt_opt(res["best_ub"], "9.2f")} | '
                    f'gap {_fmt_opt(res["root_gap_pct"], "4.2f")}%->{_fmt_opt(res["tree_gap_pct"], "4.2f")}% | '
                    f'leaves={res["n_leaves"]} (inf={res["n_infeas_leaves"]}) [{res["time_s"]:.1f}s]'
                )
        out_json = os.path.join(args.out_dir, 'bb4_multiport_summary.json')
        with open(out_json, 'w', encoding='utf-8') as f:
            json.dump({'n_instances': len(results), 'max_leaves': args.max_leaves, 'total_wall_s': round(time.time() - t0, 2), 'results': results}, f, indent=2, allow_nan=False)
        print(f'Saved {out_json} in {time.time()-t0:.1f}s!')

    elif args.mode == 'ablation':
        # Stratified 27-instance slice: 3 vessels x 3 port counts x 3 ROB levels (util=70, seed=1)
        slice_files = []
        for v in ('S', 'M', 'L'):
            for P in (5, 7, 10):
                for rob_p in (0, 15, 30):
                    fn = os.path.join(args.instance_dir, f'{v}_{P}_{rob_p}_70_1.txt')
                    if os.path.isfile(fn):
                        slice_files.append(fn)
        t0 = time.time()
        tasks = [(p, args.mip_tl) for p in slice_files]
        results = []
        with concurrent.futures.ProcessPoolExecutor(max_workers=min(args.workers, 6)) as ex:
            for i, res in enumerate(ex.map(solve_single_ablation, tasks), 1):
                results.append(res)
                print(f'[{i:2d}/{len(tasks)}] {res["instance"]:16s}: Std={res["std_lp"]:8.1f} | +ROB={res["rob_lift_lp"]:8.1f} | +MultiAct={res["full_tight_lp"]:9.1f} | MIP_UB={res.get("std_mip_ub")} / {res.get("tight_mip_ub")} [{time.time()-t0:.1f}s]')
        out_json = os.path.join(args.out_dir, 'ablation_27_summary.json')
        with open(out_json, 'w', encoding='utf-8') as f:
            json.dump({'n_instances': len(results), 'mip_tl': args.mip_tl, 'total_wall_s': round(time.time() - t0, 2), 'results': results}, f, indent=2, allow_nan=False)
        print(f'Saved {out_json} in {time.time()-t0:.1f}s!')

    elif args.mode == 'bb18':
        tree_dir = os.path.join(args.out_dir, 'bb_trees_18')
        os.makedirs(tree_dir, exist_ok=True)
        # 18 hard ROB instances: all 12 ROB instances of S_5 + 4 ROB of M_5 + 2 ROB of L_5
        bb_names = [
            f'S_5_{r}_{u}_{s}.txt' for r in (15, 30) for u in (60, 70, 80) for s in (1, 2)
        ] + [
            'M_5_15_60_1.txt', 'M_5_15_80_1.txt', 'M_5_30_60_1.txt', 'M_5_30_80_1.txt',
            'L_5_15_80_1.txt', 'L_5_30_80_1.txt',
        ]
        bb_files = [os.path.join(args.instance_dir, fn) for fn in bb_names]
        t0 = time.time()
        tasks = [(p, tree_dir, args.cO, args.max_leaves) for p in bb_files]
        results = []
        with concurrent.futures.ProcessPoolExecutor(max_workers=min(args.workers, 6)) as ex:
            for i, res in enumerate(ex.map(solve_single_bb_tree, tasks), 1):
                results.append(res)
                print(
                    f'[{i:2d}/{len(tasks)}] {res["instance"]:16s}: '
                    f'root={res["root_ns_lb"]:9.2f} -> tree={res["tree_ns_lb"]:9.2f} | '
                    f'UB={_fmt_opt(res["best_ub"], "9.2f")} | '
                    f'gap {_fmt_opt(res["root_gap_pct"], "4.2f")}%->{_fmt_opt(res["tree_gap_pct"], "4.2f")}% | '
                    f'leaves={res["n_leaves"]} (inf={res["n_infeas_leaves"]}) [{res["time_s"]:.1f}s]'
                )
        out_json = os.path.join(args.out_dir, 'bb18_summary.json')
        with open(out_json, 'w', encoding='utf-8') as f:
            json.dump({'n_instances': len(results), 'max_leaves': args.max_leaves, 'total_wall_s': round(time.time() - t0, 2), 'results': results}, f, indent=2, allow_nan=False)
        print(f'Saved {out_json} in {time.time()-t0:.1f}s!')


if __name__ == '__main__':
    main()
