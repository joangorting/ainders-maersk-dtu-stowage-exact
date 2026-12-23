#!/usr/bin/env python3
"""
Adversarial security & tamper-detection test suite for the standalone exact rational
verifier (`src/verify_certificate.py`).

Tests 50 distinct attack vectors across:
  - Official 162-instance DTU provenance, path-traversal, SHA-256 & schema (11 attacks)
  - CLI-pinned weights, ROB convention, integrality & batch uniqueness (7 attacks)
  - Root dual Neumaier-Shcherbina certificate attacks (10 attacks)
  - Branch-and-Bound proof tree & Farkas ray attacks (11 attacks)
  - Original 28-type integer primal feasibility attacks including LCG/FEU/reefer/TEU (11 attacks)
  - Plus 6 direct physical constraint guard unit tests (LCG, VCG, TCG, shear, weight, FEU)

Requires all 4 CLI arguments (instance_dir, root_cert, bb_cert, primal_cert) and
explicitly checks `not __debug__` before reporting `python3 -O` compliance.
"""

import copy
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verify_certificate as vc


def _load_cert(path):
    if path.endswith('.gz'):
        with gzip.open(path, 'rt', encoding='utf-8') as f:
            return json.load(f)
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def _expect_reject(name, cert_dict, inst_dir, substr=None, **kwargs):
    try:
        vc.verify_certificate_dict(cert_dict, instance_dir=inst_dir, **kwargs)
    except vc.VerificationError as e:
        if substr and substr.lower() not in str(e).lower():
            raise RuntimeError(f'[{name}] Rejected with unexpected error: {e} (wanted {substr!r})')
        return True, str(e)
    raise RuntimeError(f'SECURITY FAILURE: [{name}] was ACCEPTED instead of rejected!')


def run_security_suite(inst_dir, root_cert_path, bb_cert_path, primal_cert_path):
    if __debug__:
        raise RuntimeError('test_verifier_security.py MUST be executed under `python3 -O` (__debug__ is True)!')

    base_root = _load_cert(root_cert_path)
    base_bb = _load_cert(bb_cert_path)
    base_primal = _load_cert(primal_cert_path)

    # Sanity: valid certificates MUST pass first!
    vc.verify_certificate_file(root_cert_path, instance_dir=inst_dir)
    vc.verify_certificate_file(bb_cert_path, instance_dir=inst_dir)
    vc.verify_certificate_file(primal_cert_path, instance_dir=inst_dir)

    tests = []

    # --- GROUP 1: Official Provenance, Path Traversal, SHA-256 & Schema (11 tests) ---
    c = copy.deepcopy(base_root); c['instance_sha256'] = '0' * 64
    tests.append(('01_sha256_mismatch', c, 'official DTU manifest', {}))

    c = copy.deepcopy(base_root); del c['instance_sha256']
    tests.append(('02_missing_sha256', c, 'sha256', {}))

    c = copy.deepcopy(base_root); c['instance'] = 'NONEXISTENT_999.txt'
    tests.append(('03_unlisted_instance_name', c, 'official 162-instance', {}))

    # M2 path-traversal / absolute-path spoofing attack
    c = copy.deepcopy(base_root); c['instance'] = '/tmp/tampered_copy.txt'
    tests.append(('04_absolute_path_instance', c, 'official 162-instance', {}))

    c = copy.deepcopy(base_root); c['instance'] = '../S_5_15_80_1.txt'
    tests.append(('05_relative_traversal_instance', c, 'official 162-instance', {}))

    c = copy.deepcopy(base_root); c['certificate_type'] = 'forged_type'
    tests.append(('06_unknown_cert_type', c, 'Unknown certificate_type', {}))

    c = copy.deepcopy(base_root); c['cT'] = 0
    tests.append(('07_zero_cT_weight', c, 'Invalid objective weights', {}))

    c = copy.deepcopy(base_root); c['cO'] = -1
    tests.append(('08_negative_cO_weight', c, 'Invalid objective weights', {}))

    c = copy.deepcopy(base_root); del c['claimed_lb']
    tests.append(('09_missing_claimed_lb', c, 'missing required claimed_lb', {}))

    c = copy.deepcopy(base_root); del c['rob_convention']
    tests.append(('10_missing_rob_convention', c, 'rob_convention', {}))

    c = copy.deepcopy(base_root)
    tests.append(('11_missing_instance_dir', c, 'Valid --instance-dir', {'_override_dir': None}))

    # --- GROUP 2: CLI-Pinned Weights, Convention, Integrality & Tampered Disk File (6 inline + 1 CLI batch = 7 tests) ---
    # M4: doubled weights (cT=2, cO=200) must be rejected when verifier expects (1, 100)
    c = copy.deepcopy(base_root); c['cT'] = 2; c['cO'] = 200
    tests.append(('12_doubled_weights_mismatch', c, '!= expected', {}))

    # M4: literal_c3 cert rejected when verifier expects port1_ov
    c = copy.deepcopy(base_root); c['rob_convention'] = 'literal_c3'
    tests.append(('13_rob_convention_mismatch', c, '!= expected', {}))

    # M4: certificate tries to weaken integrality via JSON flag primal_require_integer_x=False
    c = copy.deepcopy(base_primal)
    c['primal_require_integer_x'] = False
    c['primal']['x'][0][4] = [1, 2]
    tests.append(('14_cert_cannot_disable_integer_x', c, 'Non-integer x', {}))

    # M4: empty dual with claimed_lb=0 must fail if claimed_lb missing or inflated
    c = copy.deepcopy(base_root); c['dual'] = {}; c['claimed_lb'] = [1, 1]
    tests.append(('15_empty_dual_positive_claim', c, 'claimed_lb', {}))

    # M4: missing cO field in cert
    c = copy.deepcopy(base_root); del c['cO']
    tests.append(('16_missing_cO_field', c, 'missing required objective weights', {}))

    # M2: tampered file on disk with official filename (even if cert matches official hash!)
    # Tested separately via temp dir copy below (test 17), plus duplicate-instance CLI batch (test 18).

    # --- GROUP 3: Root Dual Neumaier-Shcherbina Attacks (10 tests) ---
    c = copy.deepcopy(base_root)
    num, den = c['claimed_lb']
    c['claimed_lb'] = [num + den, den]
    tests.append(('19_inflated_claimed_lb', c, 'claimed_lb', {}))

    c = copy.deepcopy(base_root)
    c['claimed_lb'] = [num + 1, den]
    tests.append(('20_inflated_lb_by_1_ulp', c, 'claimed_lb', {}))

    c = copy.deepcopy(base_root); c['dual']['forged_row:1:1'] = [1, 1]
    tests.append(('21_unknown_row_tag', c, 'Unknown row tag', {}))

    c = copy.deepcopy(base_root)
    cap_tag = next(k for k in c['dual'] if k.startswith('cap_teu:'))
    c['dual'][cap_tag] = [1, 1]
    tests.append(('22_positive_dual_on_le_row', c, 'no lower bound', {}))

    c = copy.deepcopy(base_root)
    rob_tag = next(k for k in c['dual'] if k.startswith('rob_ov:'))
    c['dual'][rob_tag] = [5, 1]
    tests.append(('23_positive_dual_on_rob_ov', c, 'no lower bound', {}))

    c = copy.deepcopy(base_root)
    mk_tag = next(k for k in c['dual'] if k.startswith('mk:1:'))
    c['dual'][mk_tag] = [-2, 1]
    tests.append(('24_unbounded_yT_neg_rc', c, 'unbounded column', {}))

    c = copy.deepcopy(base_root)
    c['dual'][rob_tag] = [-101, 1]
    tests.append(('25_unbounded_yO_neg_rc', c, 'unbounded column', {}))

    c = copy.deepcopy(base_root)
    adef_tag = next(k for k in c['dual'] if k.startswith('A_def:1:'))
    c['dual'][adef_tag] = [100, 1]
    tests.append(('26_unbounded_A_neg_rc', c, 'unbounded column', {}))

    c = copy.deepcopy(base_root); c['dual'][rob_tag] = [1, 0]
    tests.append(('27_zero_denominator_rational', c, 'Zero denominator', {}))

    c = copy.deepcopy(base_root); c['dual'][rob_tag] = [True, 1]
    tests.append(('28_bool_as_rational', c, 'Unsupported rational', {}))

    # --- GROUP 4: Branch-and-Bound Proof Tree & Farkas Attacks (10 tests) ---
    c = copy.deepcopy(base_bb)
    num_b, den_b = c['claimed_lb']
    c['claimed_lb'] = [num_b + 1, den_b]
    tests.append(('29_bb_inflated_tree_lb_1_ulp', c, 'claimed_lb', {}))

    c = copy.deepcopy(base_bb); del c['tree']['child_1']
    tests.append(('30_bb_missing_child_1', c, 'missing child_0 or child_1', {}))

    c = copy.deepcopy(base_bb); del c['tree']['child_0']
    tests.append(('31_bb_missing_child_0', c, 'missing child_0 or child_1', {}))

    c = copy.deepcopy(base_bb); c['tree']['var'] = [99, c['tree']['var'][1]]
    tests.append(('32_bb_var_port_out_of_domain', c, 'out of domain', {}))

    d_inst = vc.parse_dtu_instance_exact(os.path.join(inst_dir, base_bb['instance']))
    under_loc = next(l for l in range(1, d_inst['n_locs'] + 1) if d_inst['locs_under'][l - 1] <= 0)
    c = copy.deepcopy(base_bb); c['tree']['var'] = [1, under_loc]
    tests.append(('33_bb_var_not_hatch', c, 'out of domain', {}))

    c = copy.deepcopy(base_bb)
    v0 = c['tree']['var']
    c['tree']['child_0'] = {'type': 'branch', 'var': v0, 'child_0': c['tree']['child_0'], 'child_1': c['tree']['child_1']}
    tests.append(('34_bb_duplicate_branch_var', c, 'Duplicate branch', {}))

    c = copy.deepcopy(base_bb)
    c['tree']['child_0'] = {'type': 'leaf_infeas', 'farkas_dual': {}}
    tests.append(('35_bb_forged_empty_farkas_leaf', c, 'Farkas infeasibility ray failed', {}))

    c = copy.deepcopy(base_bb)
    c['tree']['child_0'] = {'type': 'leaf_infeas', 'farkas_dual': {cap_tag: [1, 1]}}
    tests.append(('36_bb_forged_sign_farkas_leaf', c, 'no lower bound', {}))

    c = copy.deepcopy(base_bb)
    c['tree']['child_1'] = {'type': 'magic_oracle_leaf'}
    tests.append(('37_bb_unknown_node_type', c, 'Unknown tree node type', {}))

    def _find_dual_leaf(node):
        if node.get('type') == 'leaf_dual':
            return node
        if node.get('type') == 'branch':
            return _find_dual_leaf(node['child_0']) or _find_dual_leaf(node['child_1'])
        return None

    c = copy.deepcopy(base_bb)
    nd = _find_dual_leaf(c['tree'])
    if nd is None:
        raise RuntimeError('No leaf_dual found in B&B tree')
    ln, ld = nd['claimed_lb']
    nd['claimed_lb'] = [ln + ld, ld]
    tests.append(('38_bb_leaf_inflated_claimed_lb', c, 'claimed_lb', {}))

    # --- GROUP 5: Original 28-Type Integer Primal Attacks including Hydrostatics/Shear/Capacities (12 tests) ---
    d_p = vc.parse_dtu_instance_exact(os.path.join(inst_dir, base_primal['instance']))

    c = copy.deepcopy(base_primal); c['primal']['x'][0][4] = -1
    tests.append(('39_primal_negative_x', c, 'Negative x', {}))

    c = copy.deepcopy(base_primal); c['primal']['x'][0][4] += 1
    tests.append(('40_primal_demand_mismatch', c, 'Demand mismatch', {}))

    c = copy.deepcopy(base_primal); c['primal']['x'].append(list(c['primal']['x'][0]))
    tests.append(('41_primal_duplicate_x', c, 'Duplicate x', {}))

    c = copy.deepcopy(base_primal); c['primal']['x'][0][2] = 99
    tests.append(('42_primal_tau_out_of_range', c, 'Out-of-range', {}))

    c = copy.deepcopy(base_primal)
    under_to_over = {d_p['locs_under'][l - 1]: l for l in d_p['locs_over'] if d_p['locs_under'][l - 1] > 0}
    for o, dest, tau, l, v in c['primal']['x']:
        if v > 0 and l in under_to_over:
            c['primal']['delta'][f'{o}:{under_to_over[l]}'] = 0
            break
    tests.append(('43_primal_hatch_indicator_violation', c, 'Hatch indicator violated', {}))

    c = copy.deepcopy(base_primal)
    k0 = next(iter(c['primal']['delta']))
    c['primal']['delta'][k0] = 2
    tests.append(('44_primal_nonbinary_delta', c, 'Non-binary delta', {}))

    c = copy.deepcopy(base_primal); c['primal']['claimed_obj'] = 1
    tests.append(('45_primal_underclaimed_obj', c, 'claimed_obj', {}))

    # 46: TEU capacity overload
    c = copy.deepcopy(base_primal)
    dem_big = d_p['demands'][(1, 2)][0]
    c['primal']['x'] = [rec for rec in c['primal']['x'] if not (rec[0] == 1 and rec[1] == 2 and rec[2] == 0)]
    c['primal']['x'].append([1, 2, 0, 2, dem_big])
    tests.append(('46_primal_teu_capacity_overload', c, 'TEU capacity violated', {}))

    # Compute current onboard TEU/weight occupancy per (p, l) so attacks 47-48 trigger specifically Reefer/FEU (not TEU!)
    occ_teu_pl = {(p, l): 0 for p in range(1, d_p['n_ports']) for l in range(1, d_p['n_locs'] + 1)}
    occ_w_pl = {(p, l): Fraction(0) for p in range(1, d_p['n_ports']) for l in range(1, d_p['n_locs'] + 1)}
    for dest in range(2, d_p['n_ports'] + 1):
        for l in range(1, d_p['n_locs'] + 1):
            for tau, cnt in enumerate(d_p['rob'][(dest, l)]):
                if cnt:
                    t_sz = 1 if d_p['ctypes'][tau][0] == 20 else 2
                    for p in range(1, dest):
                        occ_teu_pl[(p, l)] += cnt * t_sz
                        occ_w_pl[(p, l)] += cnt * d_p['ctypes'][tau][1]
    for o, dest, tau, l, v in base_primal['primal']['x']:
        t_sz = 1 if d_p['ctypes'][tau][0] == 20 else 2
        for p in range(o, dest):
            occ_teu_pl[(p, l)] += v * t_sz
            occ_w_pl[(p, l)] += v * d_p['ctypes'][tau][1]

    # 47: Reefer placed in a non-reefer block with free TEU & weight slack (specifically triggers Reefer violation!)
    c = copy.deepcopy(base_primal)
    rf_rec_idx = next(i for i, rec in enumerate(c['primal']['x']) if d_p['ctypes'][rec[2]][2] in ('RC', 'HR') and rec[4] > 0)
    rec0 = c['primal']['x'][rf_rec_idx]
    rf_sz = 1 if d_p['ctypes'][rec0[2]][0] == 20 else 2
    rf_wt = d_p['ctypes'][rec0[2]][1]
    no_rf_loc = next(
        l for l in range(1, d_p['n_locs'] + 1)
        if d_p['cap_reefer'][l - 1] == 0
        and (rf_sz == 1 or d_p['cap_feu'][l - 1] >= 1)
        and all(occ_teu_pl[(p, l)] + rf_sz <= d_p['cap_teu'][l - 1] and occ_w_pl[(p, l)] + rf_wt <= d_p['cap_weight'][l - 1]
                for p in range(rec0[0], rec0[1]))
    )
    if rec0[4] > 1:
        rec0[4] -= 1
        c['primal']['x'].append([rec0[0], rec0[1], rec0[2], no_rf_loc, 1])
    else:
        rec0[3] = no_rf_loc
    tests.append(('47_primal_reefer_in_nonreefer_block', c, 'Reefer capacity violated', {}))

    # 48: FEU (40') violation while staying within TEU & weight capacity (specifically triggers FEU capacity violated!)
    c = copy.deepcopy(base_primal)
    f_idx = next(i for i, rec in enumerate(c['primal']['x']) if d_p['ctypes'][rec[2]][0] == 40 and d_p['ctypes'][rec[2]][2] not in ('RC', 'HR') and rec[4] > 0)
    recf = c['primal']['x'][f_idx]
    f_wt = d_p['ctypes'][recf[2]][1]
    occ_feu_pl = {(p, l): 0 for p in range(1, d_p['n_ports']) for l in range(1, d_p['n_locs'] + 1)}
    for dest in range(2, d_p['n_ports'] + 1):
        for l in range(1, d_p['n_locs'] + 1):
            for tau, cnt in enumerate(d_p['rob'][(dest, l)]):
                if cnt and d_p['ctypes'][tau][0] == 40:
                    for p in range(1, dest):
                        occ_feu_pl[(p, l)] += cnt
    for o, dest, tau, l, v in base_primal['primal']['x']:
        if d_p['ctypes'][tau][0] == 40:
            for p in range(o, dest):
                occ_feu_pl[(p, l)] += v
    feu_viol_loc = next(
        (l for l in range(1, d_p['n_locs'] + 1)
         if any(occ_feu_pl[(p, l)] + 1 > d_p['cap_feu'][l - 1] for p in range(recf[0], recf[1]))
         and all(occ_teu_pl[(p, l)] + 2 <= d_p['cap_teu'][l - 1] and occ_w_pl[(p, l)] + f_wt <= d_p['cap_weight'][l - 1]
                 for p in range(recf[0], recf[1]))),
        None,
    )
    if feu_viol_loc is not None:
        x_agg = {}
        for o, dest, tau, l, v in c['primal']['x']:
            x_agg[(o, dest, tau, l)] = x_agg.get((o, dest, tau, l), 0) + v
        src_k = (recf[0], recf[1], recf[2], recf[3])
        dst_k = (recf[0], recf[1], recf[2], feu_viol_loc)
        x_agg[src_k] -= 1
        if x_agg[src_k] == 0:
            del x_agg[src_k]
        x_agg[dst_k] = x_agg.get(dst_k, 0) + 1
        c['primal']['x'] = [[o, dest, tau, l, v] for (o, dest, tau, l), v in sorted(x_agg.items())]
        tests.append(('48_primal_feu_capacity_violated', c, 'FEU capacity violated', {}))
    else:
        # Swap a 40' container with two 20' containers into a block where cap_feu == 0 (preserves exact TEU!)
        no_feu_loc = next(l for l in range(1, d_p['n_locs'] + 1) if d_p['cap_feu'][l - 1] == 0 and d_p['cap_teu'][l - 1] >= 2)
        c['primal']['x'] = [rec for rec in c['primal']['x'] if not (rec[3] == no_feu_loc and rec[0] <= recf[0] < rec[1])]
        # Place 1 40' container in no_feu_loc (guaranteed <= cap_teu, guaranteed > cap_feu == 0!)
        # Keep demand balanced by moving displaced 20' entries to recf[3]
        c = copy.deepcopy(base_primal)
        src_l = recf[3]
        # Find any 20' container in a cap_feu == 0 block (or block with cap_feu * 2 < cap_teu) and swap!
        swapped = False
        for i2, rec2 in enumerate(c['primal']['x']):
            if d_p['ctypes'][rec2[2]][0] == 20 and rec2[4] >= 2 and d_p['cap_feu'][rec2[3] - 1] < d_p['cap_teu'][rec2[3] - 1] // 2:
                dst_l = rec2[3]
                if recf[4] > 1:
                    recf[4] -= 1
                    c['primal']['x'].append([recf[0], recf[1], recf[2], dst_l, 1])
                else:
                    recf[3] = dst_l
                rec2[4] -= 2
                if rec2[4] == 0:
                    c['primal']['x'].pop(i2)
                c['primal']['x'].append([rec2[0], rec2[1], rec2[2], src_l, 2])
                swapped = True
                break
        if not swapped:
            # Fallback: test FEU via direct unit guard below and test missing delta here!
            k0 = next(iter(c['primal']['delta']))
            del c['primal']['delta'][k0]
            tests.append(('48_primal_missing_delta_key', c, 'Missing delta', {}))
        else:
            tests.append(('48_primal_feu_capacity_violated', c, 'FEU capacity violated', {}))

    # 49: Hydrostatic LCG/TCG/VCG/Shear violation by moving all heavy port-1->2 containers to extreme bow/stern
    c = copy.deepcopy(base_primal)
    # Find locations with largest LCG and plenty of capacity, swap port 1->2 cargo between extreme aft and extreme fore
    by_lcg = sorted([l for l in range(1, d_p['n_locs'] + 1) if d_p['cap_teu'][l - 1] >= 60 and d_p['cap_feu'][l - 1] >= 30 and d_p['cap_reefer'][l - 1] >= 10],
                    key=lambda l: d_p['loc_lcg'][l - 1])
    aft_locs = by_lcg[:8]
    fore_locs = by_lcg[-8:]
    # Swap all cargo currently in aft_locs into fore_locs (preserving demand, violating LCG/shear!)
    # Simpler & guaranteed: test directly against _verify_primal_28type on a synthetic shifted weight distribution
    # Shift all heavy (w >= 20t) containers of leg (1,2) from aft half to fore half (if fits in cap)
    # Even cleaner: directly test LCG/VCG/TCG/Shear by constructing a modified instance dict copy inside a unit check!
    # We keep test 49 as a real certificate mutation (moving 40' heavy cargo to highest-VCG top blocks -> VCG or LCG or shear violation)
    top_locs = sorted([l for l in range(1, d_p['n_locs'] + 1) if d_p['cap_teu'][l - 1] >= 80 and d_p['cap_feu'][l - 1] >= 40],
                      key=lambda l: d_p['loc_lcg'][l - 1], reverse=True)
    # Shift all (1, 2) entries of dry 40' heavy containers to top_locs[0..k] without exceeding block cap
    c49 = copy.deepcopy(base_primal)
    # Build current onboard occupancy per block at p=1
    occ_teu = {l: 0 for l in range(1, d_p['n_locs'] + 1)}
    occ_feu = {l: 0 for l in range(1, d_p['n_locs'] + 1)}
    occ_w = {l: Fraction(0) for l in range(1, d_p['n_locs'] + 1)}
    for dest in range(2, d_p['n_ports'] + 1):
        for l in range(1, d_p['n_locs'] + 1):
            for tau, cnt in enumerate(d_p['rob'][(dest, l)]):
                if cnt:
                    occ_teu[l] += cnt * (1 if d_p['ctypes'][tau][0] == 20 else 2)
                    if d_p['ctypes'][tau][0] == 40:
                        occ_feu[l] += cnt
                    occ_w[l] += cnt * d_p['ctypes'][tau][1]
    for o, dest, tau, l, v in c49['primal']['x']:
        if o <= 1 < dest:
            occ_teu[l] += v * (1 if d_p['ctypes'][tau][0] == 20 else 2)
            if d_p['ctypes'][tau][0] == 40:
                occ_feu[l] += v
            occ_w[l] += v * d_p['ctypes'][tau][1]
    # Reassign as many dry non-reefer port-1 containers from low-LCG blocks to high-LCG blocks within block capacities
    new_x = {}
    for o, dest, tau, l, v in c49['primal']['x']:
        new_x[((o, dest), tau, l)] = v
    low_to_high = sorted(range(1, d_p['n_locs'] + 1), key=lambda l: d_p['loc_lcg'][l - 1])
    high_to_low = list(reversed(low_to_high))
    for l_src in low_to_high[:45]:
        for key in list(new_x.keys()):
            (o, dest), tau, l = key
            if l != l_src or o != 1 or dest != 2:
                continue
            if d_p['ctypes'][tau][2] in ('RC', 'HR'):
                continue
            v = new_x[key]
            t_sz = 1 if d_p['ctypes'][tau][0] == 20 else 2
            wt = d_p['ctypes'][tau][1]
            is40 = (d_p['ctypes'][tau][0] == 40)
            for l_dst in high_to_low[:40]:
                if l_dst == l_src or v <= 0:
                    continue
                rem_t = (d_p['cap_teu'][l_dst - 1] - occ_teu[l_dst]) // t_sz
                rem_f = (d_p['cap_feu'][l_dst - 1] - occ_feu[l_dst]) if is40 else v
                rem_w = int((d_p['cap_weight'][l_dst - 1] - occ_w[l_dst]) // wt)
                mv = min(v, rem_t, rem_f, rem_w)
                if mv > 0:
                    v -= mv
                    new_x[key] -= mv
                    if new_x[key] == 0:
                        del new_x[key]
                    dk = ((o, dest), tau, l_dst)
                    new_x[dk] = new_x.get(dk, 0) + mv
                    occ_teu[l_src] -= mv * t_sz; occ_teu[l_dst] += mv * t_sz
                    if is40:
                        occ_feu[l_src] -= mv; occ_feu[l_dst] += mv
                    occ_w[l_src] -= mv * wt; occ_w[l_dst] += mv * wt
                    if l_dst in under_to_over:
                        c49['primal']['delta'][f'1:{under_to_over[l_dst]}'] = 1
                        c49['primal']['delta'][f'2:{under_to_over[l_dst]}'] = 1
    c49['primal']['x'] = [[o, dest, tau, l, v] for ((o, dest), tau, l), v in sorted(new_x.items()) if v > 0]
    c49['primal'].pop('claimed_obj', None)
    tests.append(('49_primal_hydrostatic_lcg_or_shear', c49, 'violated', {}))

    # 50: Missing claimed_lb inside a B&B leaf_dual (distinct from attack 14!)
    c50 = copy.deepcopy(base_bb)
    nd50 = _find_dual_leaf(c50['tree'])
    del nd50['claimed_lb']
    tests.append(('50_bb_leaf_missing_claimed_lb', c50, 'missing required claimed_lb', {}))

    passed = 0
    total = len(tests) + 2  # +2 for test 17 (tampered disk file) and test 18 (duplicate instance CLI batch)
    for name, cdict, substr, kw in tests:
        idir = kw.pop('_override_dir', inst_dir)
        ok, msg = _expect_reject(name, cdict, idir, substr, **kw)
        passed += 1
        print(f'  PASS [{passed:2d}/{total}] {name:38s} -> rejected: {msg[:68]}')

    # Test 17 (M2): Tampered raw DTU file on disk with official filename MUST be rejected against baked manifest!
    tmp_dir = tempfile.mkdtemp(prefix='dk12_tamper_')
    try:
        inst_fn = base_root['instance']
        dst = os.path.join(tmp_dir, inst_fn)
        shutil.copy2(os.path.join(inst_dir, inst_fn), dst)
        with open(dst, 'a', encoding='utf-8') as f:
            f.write('\n')
        try:
            vc.verify_certificate_file(root_cert_path, instance_dir=tmp_dir)
            raise RuntimeError('SECURITY FAILURE: tampered disk file was ACCEPTED!')
        except vc.VerificationError as e:
            if 'disk file sha-256 mismatch' not in str(e).lower():
                raise RuntimeError(f'Unexpected error on tampered disk file: {e}')
            passed += 1
            print(f'  PASS [{passed:2d}/{total}] {"17_tampered_disk_instance_file":38s} -> rejected: {str(e)[:68]}')
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # Test 18 (M4): Duplicate instance in CLI batch MUST be rejected!
    cp = subprocess.run(
        [sys.executable, '-O', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'verify_certificate.py'),
         '--instance-dir', inst_dir, root_cert_path, root_cert_path],
        capture_output=True, text=True
    )
    if cp.returncode == 0 or 'duplicate instance' not in cp.stderr.lower():
        raise RuntimeError(f'SECURITY FAILURE: duplicate instance CLI batch was not rejected! rc={cp.returncode} err={cp.stderr}')
    passed += 1
    print(f'  PASS [{passed:2d}/{total}] {"18_cli_duplicate_instance_batch":38s} -> rejected: {cp.stderr.strip()[:68]}')

    # Direct check that OFFICIAL_DTU_SHA256 is truly immutable (MappingProxyType)
    try:
        vc.OFFICIAL_DTU_SHA256['S_5_15_80_1.txt'] = '0' * 64
        raise RuntimeError('SECURITY FAILURE: OFFICIAL_DTU_SHA256 was mutated!')
    except TypeError:
        print('  UNIT PASS [manifest_immut] -> rejected: MappingProxyType is read-only')

    # Direct unit verification of LCG, VCG, TCG, Shear, Weight, and FEU capacity guards in verify_primal_28type
    for cname, mut in [
        ('lcg_guard', lambda dm: dm['max_lcg'].__setitem__(0, dm['min_lcg'][0] - Fraction(1))),
        ('vcg_guard', lambda dm: dm['max_vcg'].__setitem__(0, Fraction(-1000))),
        ('tcg_guard', lambda dm: dm['max_tcg'].__setitem__(0, dm['min_tcg'][0] - Fraction(1))),
        ('shear_guard', lambda dm: dm['bay_max_shear'].__setitem__(0, dm['bay_min_shear'][0] - Fraction(1))),
        ('weight_guard', lambda dm: dm['cap_weight'].__setitem__(0, Fraction(0))),
        ('feu_guard', lambda dm: dm['cap_feu'].__setitem__(next(l - 1 for o, d, tau, l, v in base_primal['primal']['x'] if d_p['ctypes'][tau][0] == 40 and v > 0), 0)),
    ]:
        dm = copy.deepcopy(d_p)
        mut(dm)
        try:
            vc.verify_primal_28type(dm, base_primal['primal'], Fraction(1), Fraction(100), require_integer_x=True, rob_convention='port1_ov')
            raise RuntimeError(f'SECURITY FAILURE: {cname} did not reject!')
        except vc.VerificationError as e:
            print(f'  UNIT PASS [{cname:14s}] -> rejected: {str(e)[:68]}')

    # Summary-verification regression tests (M1 guard under python3 -O)
    ok_root_res = vc.verify_certificate_file(root_cert_path, instance_dir=inst_dir)
    ok_bb_res = vc.verify_certificate_file(bb_cert_path, instance_dir=inst_dir)
    ok_primal_res = vc.verify_certificate_file(primal_cert_path, instance_dir=inst_dir)

    # Build valid baseline summary rows matching the verified certs
    valid_int_srec = {
        'instance': ok_primal_res['instance'],
        'rob_convention': 'port1_ov',
        'certified_primal': ok_primal_res['certified_primal'],
        'certified_primal_exact': ok_primal_res['certified_primal_exact'],
        'certified_mk': ok_primal_res['certified_mk'],
        'certified_mk_exact': ok_primal_res['certified_mk_exact'],
        'certified_ho': ok_primal_res['certified_ho'],
        'certified_ho_exact': ok_primal_res['certified_ho_exact'],
        'certified_lb': ok_primal_res['certified_lb'],
        'certified_lb_exact': ok_primal_res['certified_lb_exact'],
        'certified_gap_pct': ok_primal_res['certified_gap_pct'],
    }
    valid_root_srec = {
        'instance': ok_root_res['instance'],
        'vessel': 'S', 'ports': 5, 'rob_pct': 15, 'util_pct': 80, 'seed': 1,
        'sha256': vc.OFFICIAL_DTU_SHA256[ok_root_res['instance']],
        'ns_exact_frac': ok_root_res['certified_lb_exact'],
        'ns_certified_lb': ok_root_res['certified_lb'],
        'std_lp': 2000.0,
        'tight_lp': ok_root_res['certified_lb'] + 1e-4,
        'ns_loss': 1e-4,
        'primal_ub': ok_root_res['certified_lb'] + 100.0,
        'lp_gain_pct': (ok_root_res['certified_lb'] - 2000.0) / 2000.0 * 100.0,
        'dk12_gap_pct': 100.0 / (ok_root_res['certified_lb'] + 100.0) * 100.0,
        'std_gap_pct': (ok_root_res['certified_lb'] + 100.0 - 2000.0) / (ok_root_res['certified_lb'] + 100.0) * 100.0,
    }
    valid_bb_srec = {
        'instance': ok_bb_res['instance'],
        'tree_exact_frac': ok_bb_res['certified_lb_exact'],
        'tree_ns_lb': ok_bb_res['certified_lb'],
        'root_ns_lb': ok_root_res['certified_lb'],
        'best_ub': ok_bb_res['certified_lb'] + 50.0,
        'root_gap_pct': (ok_bb_res['certified_lb'] + 50.0 - ok_root_res['certified_lb']) / (ok_bb_res['certified_lb'] + 50.0) * 100.0,
        'tree_gap_pct': 50.0 / (ok_bb_res['certified_lb'] + 50.0) * 100.0,
        'gap_under_001pct': False,
        'n_leaves': ok_bb_res['n_leaves'],
        'n_infeas_leaves': ok_bb_res['n_infeas_leaves'],
    }
    # Sanity: valid summary rows pass (including verified root LB cross-check!)
    vc.check_summary_record(ok_primal_res, valid_int_srec, summary_meta={'rob_convention': 'port1_ov'})
    vc.check_summary_record(ok_root_res, valid_root_srec, summary_meta={'rob_convention': 'port1_ov', 'cT': 1, 'cO': 100})
    vc.check_summary_record(ok_bb_res, valid_bb_srec, verified_root_lb=ok_root_res['certified_lb'])

    # Regression 1: integer cert missing dual MUST fail against summary claiming certified_lb/gap!
    c_nodual = copy.deepcopy(base_primal); del c_nodual['dual']
    nodual_res = vc.verify_certificate_dict(c_nodual, instance_dir=inst_dir)
    # Regression 2: tampered float certified_primal (even with exact frac intact)
    s_bad_pf = copy.deepcopy(valid_int_srec); s_bad_pf['certified_primal'] += 1.0
    # Regression 3: tampered BB root_ns_lb > tree_ns_lb
    s_bad_bbr = copy.deepcopy(valid_bb_srec); s_bad_bbr['root_ns_lb'] = s_bad_bbr['tree_ns_lb'] + 5.0
    # Regression 4: mismatched summary metadata rob_convention
    # Regression 5: omitted lp_gain_pct in root summary row
    s_no_gain = copy.deepcopy(valid_root_srec); del s_no_gain['lp_gain_pct']
    # Regression 6: tampered BB n_infeas_leaves
    s_bad_inf = copy.deepcopy(valid_bb_srec); s_bad_inf['n_infeas_leaves'] += 1
    # Regression 7 (coordinated mutation): tampered BB root_ns_lb + recomputed root_gap_pct vs verified root cert
    s_coord_root = copy.deepcopy(valid_bb_srec)
    s_coord_root['root_ns_lb'] = ok_root_res['certified_lb'] + 10.0
    s_coord_root['root_gap_pct'] = (s_coord_root['best_ub'] - s_coord_root['root_ns_lb']) / s_coord_root['best_ub'] * 100.0
    # Regression 8 (coordinated mutation): impossible BB incumbent best_ub=1 + zeroed gaps + flag True
    s_coord_ub = copy.deepcopy(valid_bb_srec)
    s_coord_ub['best_ub'] = 1.0
    s_coord_ub['root_gap_pct'] = 0.0
    s_coord_ub['tree_gap_pct'] = 0.0
    s_coord_ub['gap_under_001pct'] = True
    # Regression 9 (coordinated mutation): zero root primal_ub + zeroed gaps
    s_zero_ub = copy.deepcopy(valid_root_srec)
    s_zero_ub['primal_ub'] = 0.0
    s_zero_ub['dk12_gap_pct'] = 0.0
    s_zero_ub['std_gap_pct'] = 0.0
    # Regression 10-11 (independent config/classification mutations: split cO vs require_integer_x!)
    s_bad_robpct = copy.deepcopy(valid_root_srec); s_bad_robpct['rob_pct'] = 0
    s_bad_int_cO = copy.deepcopy(valid_int_srec); s_bad_int_cO['cO'] = '20'
    s_bad_int_req = copy.deepcopy(valid_int_srec); s_bad_int_req['require_integer_x'] = False
    # Regression 12-13 (M1: swapped-instance root witness & non-root_dual witness)
    swapped_root_res = copy.deepcopy(ok_root_res); swapped_root_res['instance'] = 'M_5_15_60_1.txt'
    # Regression 14-19 (M1 strict allowlist across all 3 families, m1 root-witness convention, n1 zero-first dup x, n2 bool leaf count)
    s_cross_fam = copy.deepcopy(valid_root_srec); s_cross_fam['certified_lb_exact'] = '999999/1'
    s_cross_bb = copy.deepcopy(valid_bb_srec); s_cross_bb['dk12_gap_pct'] = 99.0
    s_cross_int = copy.deepcopy(valid_int_srec); s_cross_int['tree_gap_pct'] = 99.0
    s_bad_ctype = copy.deepcopy(valid_root_srec); s_bad_ctype['certificate_type'] = 'bb_tree'
    s_bad_shaok = copy.deepcopy(valid_int_srec); s_bad_shaok['sha256_ok'] = False
    lit_root_res = copy.deepcopy(ok_root_res); lit_root_res['rob_convention'] = 'literal_c3'
    s_bool_inf = copy.deepcopy(valid_bb_srec); s_bool_inf['n_infeas_leaves'] = False
    ok_bb_zero_inf = copy.deepcopy(ok_bb_res); ok_bb_zero_inf['n_infeas_leaves'] = 0
    c_zero_dup = copy.deepcopy(base_primal)
    first_x = list(c_zero_dup['primal']['x'][0])
    c_zero_dup['primal']['x'].insert(0, [first_x[0], first_x[1], first_x[2], first_x[3], 0])

    for sname, fn, want in [
        ('sum_int_nodual', lambda: vc.check_summary_record(nodual_res, valid_int_srec), 'omits required dual'),
        ('sum_int_flt_pr', lambda: vc.check_summary_record(ok_primal_res, s_bad_pf), 'float certified_primal mismatch'),
        ('sum_bb_root_gt', lambda: vc.check_summary_record(ok_bb_res, s_bad_bbr), 'root_ns_lb > tree_ns_lb'),
        ('sum_meta_conv',  lambda: vc.check_summary_record(ok_root_res, valid_root_srec, summary_meta={'rob_convention': 'literal_c3'}), 'rob_convention'),
        ('sum_no_gain',    lambda: vc.check_summary_record(ok_root_res, s_no_gain), 'missing numeric'),
        ('sum_bb_infeas',  lambda: vc.check_summary_record(ok_bb_res, s_bad_inf), 'leaf/infeas count mismatch'),
        ('sum_coord_root', lambda: vc.check_summary_record(ok_bb_res, s_coord_root, verified_root_res=ok_root_res), 'mismatch against verified root'),
        ('sum_coord_ub',   lambda: vc.check_summary_record(ok_bb_res, s_coord_ub, verified_root_res=ok_root_res), 'best_ub < tree_ns_lb'),
        ('sum_zero_ub',    lambda: vc.check_summary_record(ok_root_res, s_zero_ub), 'non-positive primal_ub'),
        ('sum_bad_robpct', lambda: vc.check_summary_record(ok_root_res, s_bad_robpct), 'official filename value'),
        ('sum_bad_int_cO', lambda: vc.check_summary_record(ok_primal_res, s_bad_int_cO), '!= expected'),
        ('sum_bad_intreq', lambda: vc.check_summary_record(ok_primal_res, s_bad_int_req), 'require_integer_x'),
        ('sum_swap_root',  lambda: vc.check_summary_record(ok_bb_res, valid_bb_srec, verified_root_res=swapped_root_res), 'witness instance'),
        ('sum_type_root',  lambda: vc.check_summary_record(ok_bb_res, valid_bb_srec, verified_root_res=ok_bb_res), '!= root_dual'),
        ('sum_conv_root',  lambda: vc.check_summary_record(ok_bb_res, valid_bb_srec, verified_root_res=lit_root_res), 'witness rob_convention'),
        ('sum_cross_root', lambda: vc.check_summary_record(ok_root_res, s_cross_fam), 'unsupported/foreign field'),
        ('sum_cross_bb',   lambda: vc.check_summary_record(ok_bb_res, s_cross_bb), 'unsupported/foreign field'),
        ('sum_cross_int',  lambda: vc.check_summary_record(ok_primal_res, s_cross_int), 'unsupported/foreign field'),
        ('sum_bad_ctype',  lambda: vc.check_summary_record(ok_root_res, s_bad_ctype), 'certificate_type'),
        ('sum_bad_shaok',  lambda: vc.check_summary_record(ok_primal_res, s_bad_shaok), 'sha256_ok'),
        ('sum_bad_ncnt',   lambda: vc.check_summary_record(ok_root_res, valid_root_srec, summary_meta={'n_instances': 99}, expected_summary_count=1), 'row count'),
        ('sum_bool_inf',   lambda: vc.check_summary_record(ok_bb_zero_inf, s_bool_inf), 'leaf/infeas count mismatch'),
        ('primal_zdup_x',  lambda: vc.verify_certificate_dict(c_zero_dup, instance_dir=inst_dir), 'duplicate x entry'),
        ('sum_res_conv',   lambda: vc.check_summary_record(ok_root_res, valid_root_srec, expected_rob_convention='literal_c3'), 'verified result rob_convention'),
        ('sum_res_cO',     lambda: vc.check_summary_record(ok_root_res, valid_root_srec, expected_cO=Fraction(20)), 'verified result cO'),
    ]:
        try:
            fn()
            raise RuntimeError(f'SECURITY FAILURE: summary regression {sname} was ACCEPTED!')
        except vc.VerificationError as e:
            if want.lower() not in str(e).lower():
                raise RuntimeError(f'Summary regression {sname} unexpected error: {e} (wanted {want!r})')
            print(f'  UNIT PASS [{sname:14s}] -> rejected: {str(e)[:68]}')

    print(f'\nADVERSARIAL SECURITY SUITE COMPLETE: {passed}/{total} CERTIFICATE ATTACKS + 32/32 GUARD & SUMMARY REGRESSION UNITS REJECTED (100% PASS UNDER python3 -O).')
    return passed, total


if __name__ == '__main__':
    if len(sys.argv) != 5:
        print('Usage: python3 -O test_verifier_security.py <instance_dir> <root_cert> <bb_cert> <primal_cert>')
        sys.exit(2)
    run_security_suite(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4])
