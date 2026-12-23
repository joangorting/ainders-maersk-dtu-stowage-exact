#!/usr/bin/env python3
"""
Deterministic script reproducing `results/sparsity_stats_162.json` directly from the
162 raw DTU Maritime Lab Master Planning benchmark files (DOI 10.11583/DTU.22293412).
Computes exact 28-type and merged 20-type cargo column counts and exact dense-vs-sparse
nonzero reduction across weight, LCG/VCG/TCG stability, shear, and makespan rows.
"""
import argparse
from fractions import Fraction
import glob
import json
import os
import statistics


def compute_sparsity_stats(instance_dir, out_json):
    files = sorted(glob.glob(os.path.join(instance_dir, '*.txt')))
    if len(files) != 162:
        raise RuntimeError(f'Expected 162 DTU instances, found {len(files)}')
    ratios, x28s, x20s = [], [], []
    for p in files:
        lines = open(p, 'r', encoding='utf-8').read().splitlines()
        it = iter(lines)
        P, B, L, n_bins, T = map(int, next(it).split())
        next(it); next(it)
        for _ in range(B):
            next(it)
        loc_bay = list(map(int, next(it).split()))
        cap_teu = list(map(int, next(it).split()))
        cap_feu = list(map(int, next(it).split()))
        cap_r = list(map(int, next(it).split()))
        next(it)  # cap_weight
        loc_lcg = [Fraction(s) for s in next(it).split()]
        loc_vcg = [Fraction(s) for s in next(it).split()]
        loc_tcg = [Fraction(s) for s in next(it).split()]
        for _ in range(P - 1):
            next(it)
        bay_bins = [list(map(int, next(it).split())) for _ in range(n_bins)]
        for _ in range(13):
            next(it)
        ctypes = []
        for _ in range(T):
            lt, wt, ct = next(it).split()
            ctypes.append((int(lt), wt, ct in ('RC', 'HR')))
        m_map = {}
        old_to_new = []
        for lt, wt, isr in ctypes:
            k = (lt, wt, isr)
            if k not in m_map:
                m_map[k] = len(m_map)
            old_to_new.append(m_map[k])
        Tm = len(m_map)
        m_meta = {v: k for k, v in m_map.items()}
        dem28 = {}
        for o in range(1, P + 1):
            for dest in range(o + 1, P + 1):
                vals = list(map(int, next(it).split()))
                dem28[(vals[0], vals[1])] = vals[2:]

        nx28 = 0
        bay_on = {(pp, bb): 0 for pp in range(1, P) for bb in range(1, B + 1)}
        bay_act = {(pp, bb): 0 for pp in range(1, P + 1) for bb in range(1, B + 1)}
        on_lcg_nz = {pp: 0 for pp in range(1, P)}
        on_vcg_nz = {pp: 0 for pp in range(1, P)}
        on_tcg_nz = {pp: 0 for pp in range(1, P)}
        sp_stab_nz = (
            sum(1 for v in loc_lcg if v != 0)
            + sum(1 for v in loc_vcg if v != 0)
            + sum(1 for v in loc_tcg if v != 0)
        )
        for (o, dest), arr in dem28.items():
            for tau, dv in enumerate(arr):
                if dv <= 0:
                    continue
                is40 = (ctypes[tau][0] == 40)
                isr = ctypes[tau][2]
                for l in range(1, L + 1):
                    if cap_teu[l - 1] == 0 or (is40 and cap_feu[l - 1] == 0) or (isr and cap_r[l - 1] == 0):
                        continue
                    nx28 += 1
                    bb = loc_bay[l - 1]
                    bay_act[(o, bb)] += 1
                    bay_act[(dest, bb)] += 1
                    has_lcg = (loc_lcg[l - 1] != 0)
                    has_vcg = (loc_vcg[l - 1] != 0)
                    has_tcg = (loc_tcg[l - 1] != 0)
                    for pp in range(o, dest):
                        bay_on[(pp, bb)] += 1
                        if has_lcg:
                            on_lcg_nz[pp] += 1
                        if has_vcg:
                            on_vcg_nz[pp] += 1
                        if has_tcg:
                            on_tcg_nz[pp] += 1

        nx20 = 0
        for (o, dest), arr in dem28.items():
            m_dem = [0] * Tm
            for tau, dv in enumerate(arr):
                m_dem[old_to_new[tau]] += dv
            for m, dv in enumerate(m_dem):
                if dv <= 0:
                    continue
                is40 = (m_meta[m][0] == 40)
                isr = m_meta[m][2]
                for l in range(1, L + 1):
                    if cap_teu[l - 1] == 0 or (is40 and cap_feu[l - 1] == 0) or (isr and cap_r[l - 1] == 0):
                        continue
                    nx20 += 1

        sp_nnz = 0
        dn_nnz = 0
        for pp in range(1, P):
            tot_on = sum(bay_on[(pp, bb)] for bb in range(1, B + 1))
            sp_nnz += tot_on + L + sp_stab_nz + L + (2 * B - 1)
            dn_nnz += tot_on + on_lcg_nz[pp] + on_vcg_nz[pp] + on_tcg_nz[pp]
            cum = 0
            for bb in range(1, B + 1):
                cum += bay_on[(pp, bb)]
                dn_nnz += cum
        for pp in range(1, P + 1):
            tot_act = sum(bay_act[(pp, bb)] for bb in range(1, B + 1))
            sp_nnz += tot_act + B + 3 * n_bins
            for b1, b2 in bay_bins:
                dn_nnz += bay_act[(pp, b1)] + bay_act[(pp, b2)] + 1

        ratios.append(dn_nnz / sp_nnz)
        x28s.append(nx28)
        x20s.append(nx20)

    summary = {
        'n_instances': len(files),
        'x28_min': min(x28s),
        'x28_med': int(statistics.median(x28s)),
        'x28_max': max(x28s),
        'x20_min': min(x20s),
        'x20_med': int(statistics.median(x20s)),
        'x20_max': max(x20s),
        'ratio_min': round(min(ratios), 3),
        'ratio_med': round(statistics.median(ratios), 3),
        'ratio_max': round(max(ratios), 3),
    }
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(summary, f, indent=2)
    print('Saved', out_json, summary)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--instance-dir', required=True)
    ap.add_argument('--out-json', required=True)
    args = ap.parse_args()
    compute_sparsity_stats(args.instance_dir, args.out_json)
