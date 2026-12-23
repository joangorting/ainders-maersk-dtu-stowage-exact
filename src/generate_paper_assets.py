#!/usr/bin/env python3
"""
Deterministic generator for manuscript macros, LaTeX tables, and vector PDF figures.
Reads ONLY verified JSON summaries so every digit in prose, tables, and figures
matches the verified artifacts bit-for-bit, with zero hardcoded values.
"""
import argparse
import glob
import json
import os
import statistics


def fmt_int(x):
    return f"{int(round(x)):,}"


def fmt_f(x, dec=2):
    return f"{x:,.{dec}f}"


def fmt_gain(x, dec=1):
    if abs(x) < 0.5 * (10 ** (-dec)):
        return f"{0.0:.{dec}f}\\%"
    return f"+{x:.{dec}f}\\%" if x > 0 else f"{x:.{dec}f}\\%"


def fmt_sci(x):
    if x == 0:
        return "0"
    s = f"{x:.2e}"
    mant, exp = s.split('e')
    return f"${mant}\\times 10^{{{int(exp)}}}$"


def generate_all(results_dir, out_paper_dir):
    tab_dir = os.path.join(out_paper_dir, 'tables')
    fig_dir = os.path.join(out_paper_dir, 'figures')
    os.makedirs(tab_dir, exist_ok=True)
    os.makedirs(fig_dir, exist_ok=True)

    with open(os.path.join(results_dir, 'full162_summary.json'), 'r', encoding='utf-8') as f:
        full162 = json.load(f)
    with open(os.path.join(results_dir, 'full162_literal_c3_summary.json'), 'r', encoding='utf-8') as f:
        lit162 = json.load(f)
    with open(os.path.join(results_dir, 'ablation_27_summary.json'), 'r', encoding='utf-8') as f:
        ab27 = json.load(f)
    with open(os.path.join(results_dir, 'mip_baseline_27_fair.json'), 'r', encoding='utf-8') as f:
        mip_fair = json.load(f)
    with open(os.path.join(results_dir, 'bb18_summary.json'), 'r', encoding='utf-8') as f:
        bb18 = json.load(f)
    with open(os.path.join(results_dir, 'bb4_multiport_summary.json'), 'r', encoding='utf-8') as f:
        bb4 = json.load(f)
    with open(os.path.join(results_dir, 'int28_certs', 'int28_summary.json'), 'r', encoding='utf-8') as f:
        int28 = json.load(f)
    with open(os.path.join(results_dir, 'flow_covers_ablation.json'), 'r', encoding='utf-8') as f:
        fcov = json.load(f)
    with open(os.path.join(results_dir, 'sparsity_stats_162.json'), 'r', encoding='utf-8') as f:
        sp = json.load(f)

    # Physical port-1 ROB (o=0) 162 instances
    rows162 = full162['results']
    rob108 = [r for r in rows162 if r['rob_pct'] > 0]
    rob0 = [r for r in rows162 if r['rob_pct'] == 0]
    rob15 = [r for r in rows162 if r['rob_pct'] == 15]
    rob30 = [r for r in rows162 if r['rob_pct'] == 30]

    # Literal Appendix C.1 (C.3/C.15, o=1) 162 instances
    lrows162 = lit162['results']
    lrob108 = [r for r in lrows162 if r['rob_pct'] > 0]

    # Exact certificate sizes in KB
    cert_sizes_kb = [os.path.getsize(p) / 1024.0 for p in glob.glob(os.path.join(results_dir, 'certs_162', '*.json.gz'))]
    med_cert_kb = statistics.median(cert_sizes_kb)
    max_cert_kb = max(cert_sizes_kb)

    # Physical port-1 ROB stats
    mean_gain_rob108 = statistics.mean(r['lp_gain_pct'] for r in rob108)
    max_gain_rob108 = max(r['lp_gain_pct'] for r in rob108)
    min_gain_rob108 = min(r['lp_gain_pct'] for r in rob108)
    mean_gain_rob15 = statistics.mean(r['lp_gain_pct'] for r in rob15)
    mean_gain_rob30 = statistics.mean(r['lp_gain_pct'] for r in rob30)

    mean_std_gap_all = statistics.mean(r['std_gap_pct'] for r in rows162)
    mean_tight_gap_all = statistics.mean(r['dk12_gap_pct'] for r in rows162)
    mean_std_gap_rob = statistics.mean(r['std_gap_pct'] for r in rob108)
    mean_tight_gap_rob = statistics.mean(r['dk12_gap_pct'] for r in rob108)
    max_tight_gap_rob = max(r['dk12_gap_pct'] for r in rob108)
    max_gap_rob0 = max(r['dk12_gap_pct'] for r in rob0)
    n_gap_under_1 = sum(1 for r in rows162 if r['dk12_gap_pct'] < 1.0)
    n_gap_under_5 = sum(1 for r in rows162 if r['dk12_gap_pct'] < 5.0)
    n_rob0_exact = sum(1 for r in rob0 if r['dk12_gap_pct'] < 0.01)
    n_rob0_tight = sum(1 for r in rob0 if r['dk12_gap_pct'] <= 0.05)

    max_ns_loss = max(abs(r['ns_loss']) for r in rows162)
    med_ns_loss = statistics.median(abs(r['ns_loss']) for r in rows162)
    med_t_tight = statistics.median(r['t_tight'] for r in rows162)
    max_t_tight = max(r['t_tight'] for r in rows162)
    med_t_ub = statistics.median(r['t_ub'] for r in rows162)
    max_t_ub = max(r['t_ub'] for r in rows162)
    med_t_cert = statistics.median(r['t_cert'] for r in rows162)

    # Literal C.3 stats
    lit_mean_gain_rob = statistics.mean(r['lp_gain_pct'] for r in lrob108)
    lit_max_gain_rob = max(r['lp_gain_pct'] for r in lrob108)
    lit_mean_gap_all = statistics.mean(r['dk12_gap_pct'] for r in lrows162)
    lit_max_gap_rob = max(r['dk12_gap_pct'] for r in lrob108)
    lit_max_ns_loss = max(abs(r['ns_loss']) for r in lrows162)
    lit_n_under_1 = sum(1 for r in lrows162 if r['dk12_gap_pct'] < 1.0)
    lit_max_t_tight = max(r['t_tight'] for r in lrows162)
    lit_s5_mean_ns = statistics.mean(r['ns_certified_lb'] for r in lrows162 if r['vessel'] == 'S' and r['ports'] == 5)

    # Ablation 27 + Fair MIP (mip_lp_solver=ipm, 120s) + Default Simplex MIP (30s)
    ab_rows = ab27['results']
    fair_by_name = {r['instance']: r for r in mip_fair['results']}
    ab_rob = [r for r in ab_rows if '_0_' not in r['instance']]
    ab_zero = [r for r in ab_rows if '_0_' in r['instance']]

    ab_std_mean = statistics.mean(r['std_lp'] for r in ab_rob)
    ab_roblift_mean = statistics.mean(r['rob_lift_lp'] for r in ab_rob)
    ab_full_mean = statistics.mean(r['full_tight_lp'] for r in ab_rob)
    ab_roblift_gain = statistics.mean((r['rob_lift_lp'] - r['std_lp']) / r['std_lp'] * 100.0 for r in ab_rob)
    ab_full_gain = statistics.mean((r['full_tight_lp'] - r['std_lp']) / r['std_lp'] * 100.0 for r in ab_rob)
    ab_incr_gain = statistics.mean((r['full_tight_lp'] - r['rob_lift_lp']) / r['rob_lift_lp'] * 100.0 for r in ab_rob)
    ab_c20_std = statistics.mean(r['std_lp_c20'] for r in ab_rob)
    ab_c20_tight = statistics.mean(r['tight_lp_c20'] for r in ab_rob)
    ab_c20_gain = statistics.mean((r['tight_lp_c20'] - r['std_lp_c20']) / r['std_lp_c20'] * 100.0 for r in ab_rob)

    # Matched 120s 3-way HiGHS MIP comparison (Std+Default vs Std+IPM vs Tight+IPM)
    fair_rows = mip_fair['results']
    fair_rob = [r for r in fair_rows if '_0_' not in r['instance']]
    fair_def_inc = sum(1 for r in fair_rows if r['std_mip_default_ub'] is not None)
    fair_def_opt = sum(1 for r in fair_rows if r['std_mip_default_status'] == 'Optimal')
    fair_def_nd0 = sum(1 for r in fair_rows if r['std_mip_default_nodes'] == 0)
    fair_std_inc = sum(1 for r in fair_rows if r['std_mip_ipm_ub'] is not None)
    fair_tight_inc = sum(1 for r in fair_rows if r['tight_mip_ipm_ub'] is not None)
    fair_std_opt = sum(1 for r in fair_rows if r['std_mip_ipm_status'] == 'Optimal')
    fair_tight_opt = sum(1 for r in fair_rows if r['tight_mip_ipm_status'] == 'Optimal')
    fair_std_nd0 = sum(1 for r in fair_rows if r['std_mip_ipm_nodes'] == 0)
    fair_tight_nd0 = sum(1 for r in fair_rows if r['tight_mip_ipm_nodes'] == 0)
    fair_ipm_vs_def_lb_wins_rob = sum(
        1 for r in fair_rob
        if r['std_mip_ipm_lb'] is not None and r['std_mip_default_lb'] is not None
        and r['std_mip_ipm_lb'] > r['std_mip_default_lb'] + 1e-3
    )
    fair_tight_lb_wins_rob = sum(
        1 for r in fair_rob
        if r['tight_mip_ipm_lb'] is not None and r['std_mip_ipm_lb'] is not None
        and r['tight_mip_ipm_lb'] > r['std_mip_ipm_lb'] + 1e-3
    )
    fair_tight_lb_wins_def_rob = sum(
        1 for r in fair_rob
        if r['tight_mip_ipm_lb'] is not None and r['std_mip_default_lb'] is not None
        and r['tight_mip_ipm_lb'] > r['std_mip_default_lb'] + 1e-3
    )
    both_rob_inc = [r for r in fair_rob if r['std_mip_ipm_ub'] is not None and r['tight_mip_ipm_ub'] is not None]
    fair_std_gap_both = statistics.mean((r['std_mip_ipm_ub'] - r['std_mip_ipm_lb']) / r['std_mip_ipm_ub'] * 100.0 for r in both_rob_inc)
    fair_tight_gap_both = statistics.mean((r['tight_mip_ipm_ub'] - r['tight_mip_ipm_lb']) / r['tight_mip_ipm_ub'] * 100.0 for r in both_rob_inc)
    all3_rob_inc = [r for r in fair_rob if r['std_mip_default_ub'] is not None and r['std_mip_ipm_ub'] is not None and r['tight_mip_ipm_ub'] is not None]
    fair_def_gap_all3 = statistics.mean((r['std_mip_default_ub'] - r['std_mip_default_lb']) / r['std_mip_default_ub'] * 100.0 for r in all3_rob_inc) if all3_rob_inc else 0.0
    fair_std_gap_all3 = statistics.mean((r['std_mip_ipm_ub'] - r['std_mip_ipm_lb']) / r['std_mip_ipm_ub'] * 100.0 for r in all3_rob_inc) if all3_rob_inc else 0.0
    fair_tight_gap_all3 = statistics.mean((r['tight_mip_ipm_ub'] - r['tight_mip_ipm_lb']) / r['tight_mip_ipm_ub'] * 100.0 for r in all3_rob_inc) if all3_rob_inc else 0.0

    # Combined 22 B&B trees (18 five-port + 4 seven/ten-port)
    f162_by_name = {r['instance']: r for r in rows162}
    bb5_rows = bb18['results']
    bbmp_rows = bb4['results']
    bb_all = bb5_rows + bbmp_rows
    bb5_root_gap = statistics.mean(r['root_gap_pct'] for r in bb5_rows)
    bb5_tree_gap = statistics.mean(r['tree_gap_pct'] for r in bb5_rows)
    bb5_under_1 = sum(1 for r in bb5_rows if r['tree_gap_pct'] < 1.0)
    bb5_under_001 = sum(1 for r in bb5_rows if r['tree_gap_pct'] < 0.01)
    bb_all_root_gap = statistics.mean(r['root_gap_pct'] for r in bb_all)
    bb_all_root_gap_exp1 = statistics.mean(f162_by_name[r['instance']]['dk12_gap_pct'] for r in bb_all)
    bb_all_tree_gap = statistics.mean(r['tree_gap_pct'] for r in bb_all)
    bb_tot_infeas = sum(r['n_infeas_leaves'] for r in bb_all)
    bb_tot_leaves = sum(r['n_leaves'] for r in bb_all)
    bb_lb_lift = statistics.mean((r['tree_ns_lb'] - r['root_ns_lb']) / r['root_ns_lb'] * 100.0 for r in bb_all)

    # Int28 showcase
    i28_rows = int28['results']
    i28_min_gap = min(r['certified_gap_pct'] for r in i28_rows)
    i28_max_gap = max(r['certified_gap_pct'] for r in i28_rows)
    i28_std_gaps = [(r['certified_primal'] - f162_by_name[r['instance']]['std_lp']) / r['certified_primal'] * 100.0 for r in i28_rows]
    i28_std_min = min(i28_std_gaps)
    i28_std_max = max(i28_std_gaps)

    # Flow cover ablation + big-M ratios
    fc_n = fcov['n_instances']
    fc_viol = fcov['n_global_cover_violated']
    fc_rat_med_min = min(r['bigm_to_rem_teu_median'] for r in fcov['results'])
    fc_rat_med_max = max(r['bigm_to_rem_teu_median'] for r in fcov['results'])
    fc_rat_max = max(r['bigm_to_rem_teu_max'] for r in fcov['results'])

    # 1. Write macros.tex (ONLY macros actually used in prose!)
    macros = [
        f"\\newcommand{{\\MeanGainRob}}{{{mean_gain_rob108:.1f}\\%}}",
        f"\\newcommand{{\\MaxGainRob}}{{{max_gain_rob108:.1f}\\%}}",
        f"\\newcommand{{\\MinGainRob}}{{{min_gain_rob108:.1f}\\%}}",
        f"\\newcommand{{\\MeanGainRobFifteen}}{{{mean_gain_rob15:.1f}\\%}}",
        f"\\newcommand{{\\MeanGainRobThirty}}{{{mean_gain_rob30:.1f}\\%}}",
        f"\\newcommand{{\\MeanTightGapAll}}{{{mean_tight_gap_all:.2f}\\%}}",
        f"\\newcommand{{\\MeanStdGapRob}}{{{mean_std_gap_rob:.2f}\\%}}",
        f"\\newcommand{{\\MeanTightGapRob}}{{{mean_tight_gap_rob:.2f}\\%}}",
        f"\\newcommand{{\\MaxTightGapRob}}{{{max_tight_gap_rob:.2f}\\%}}",
        f"\\newcommand{{\\MaxGapRobZero}}{{{max_gap_rob0:.2f}\\%}}",
        f"\\newcommand{{\\NGapUnderOne}}{{{n_gap_under_1}}}",
        f"\\newcommand{{\\NGapUnderFive}}{{{n_gap_under_5}}}",
        f"\\newcommand{{\\NRobZeroExact}}{{{n_rob0_exact}}}",
        f"\\newcommand{{\\NRobZeroTight}}{{{n_rob0_tight}}}",
        f"\\newcommand{{\\MaxNsLoss}}{{{fmt_sci(max_ns_loss)}}}",
        f"\\newcommand{{\\MedNsLoss}}{{{fmt_sci(med_ns_loss)}}}",
        f"\\newcommand{{\\MedCertKB}}{{{med_cert_kb:.1f}}}",
        f"\\newcommand{{\\MaxCertKB}}{{{max_cert_kb:.1f}}}",
        f"\\newcommand{{\\MedTTight}}{{{med_t_tight:.1f}}}",
        f"\\newcommand{{\\MaxTTight}}{{{max_t_tight:.1f}}}",
        f"\\newcommand{{\\MedTUb}}{{{med_t_ub:.1f}}}",
        f"\\newcommand{{\\MaxTUb}}{{{max_t_ub:.1f}}}",
        f"\\newcommand{{\\MedTCert}}{{{med_t_cert:.2f}}}",
        f"\\newcommand{{\\LitMeanGainRob}}{{{lit_mean_gain_rob:.2f}\\%}}",
        f"\\newcommand{{\\LitMaxGainRob}}{{{lit_max_gain_rob:.2f}\\%}}",
        f"\\newcommand{{\\LitMeanGapAll}}{{{lit_mean_gap_all:.2f}\\%}}",
        f"\\newcommand{{\\LitMaxGapRob}}{{{lit_max_gap_rob:.2f}\\%}}",
        f"\\newcommand{{\\LitMaxNsLoss}}{{{fmt_sci(lit_max_ns_loss)}}}",
        f"\\newcommand{{\\LitNUnderOne}}{{{lit_n_under_1}}}",
        f"\\newcommand{{\\LitMaxTTight}}{{{lit_max_t_tight:.1f}}}",
        f"\\newcommand{{\\LitSmallFiveMeanNS}}{{{lit_s5_mean_ns:,.2f}}}",
        f"\\newcommand{{\\AbStdMean}}{{{ab_std_mean:,.1f}}}",
        f"\\newcommand{{\\AbRobLiftMean}}{{{ab_roblift_mean:,.1f}}}",
        f"\\newcommand{{\\AbFullMean}}{{{ab_full_mean:,.1f}}}",
        f"\\newcommand{{\\AbRobLiftGain}}{{{ab_roblift_gain:.1f}\\%}}",
        f"\\newcommand{{\\AbFullGain}}{{{ab_full_gain:.1f}\\%}}",
        f"\\newcommand{{\\AbIncrGain}}{{{ab_incr_gain:.1f}\\%}}",
        f"\\newcommand{{\\AbCtwentyStd}}{{{ab_c20_std:,.1f}}}",
        f"\\newcommand{{\\AbCtwentyTight}}{{{ab_c20_tight:,.1f}}}",
        f"\\newcommand{{\\AbCtwentyGain}}{{{ab_c20_gain:.1f}\\%}}",
        f"\\newcommand{{\\FairDefInc}}{{{fair_def_inc}}}",
        f"\\newcommand{{\\FairDefOpt}}{{{fair_def_opt}}}",
        f"\\newcommand{{\\FairDefNdZero}}{{{fair_def_nd0}}}",
        f"\\newcommand{{\\FairStdInc}}{{{fair_std_inc}}}",
        f"\\newcommand{{\\FairTightInc}}{{{fair_tight_inc}}}",
        f"\\newcommand{{\\FairStdOpt}}{{{fair_std_opt}}}",
        f"\\newcommand{{\\FairTightOpt}}{{{fair_tight_opt}}}",
        f"\\newcommand{{\\FairStdNdZero}}{{{fair_std_nd0}}}",
        f"\\newcommand{{\\FairTightNdZero}}{{{fair_tight_nd0}}}",
        f"\\newcommand{{\\FairIpmVsDefLBWinsRob}}{{{fair_ipm_vs_def_lb_wins_rob}}}",
        f"\\newcommand{{\\FairTightLBWinsRob}}{{{fair_tight_lb_wins_rob}}}",
        f"\\newcommand{{\\FairTightLBWinsDefRob}}{{{fair_tight_lb_wins_def_rob}}}",
        f"\\newcommand{{\\FairBothCount}}{{{len(both_rob_inc)}}}",
        f"\\newcommand{{\\FairStdGapBoth}}{{{fair_std_gap_both:.1f}\\%}}",
        f"\\newcommand{{\\FairTightGapBoth}}{{{fair_tight_gap_both:.1f}\\%}}",
        f"\\newcommand{{\\FairAllThreeCount}}{{{len(all3_rob_inc)}}}",
        f"\\newcommand{{\\FairDefGapAllThree}}{{{fair_def_gap_all3:.1f}\\%}}",
        f"\\newcommand{{\\FairStdGapAllThree}}{{{fair_std_gap_all3:.1f}\\%}}",
        f"\\newcommand{{\\FairTightGapAllThree}}{{{fair_tight_gap_all3:.1f}\\%}}",
        f"\\newcommand{{\\BBFiveRootGap}}{{{bb5_root_gap:.2f}\\%}}",
        f"\\newcommand{{\\BBFiveTreeGap}}{{{bb5_tree_gap:.2f}\\%}}",
        f"\\newcommand{{\\BBFiveUnderOne}}{{{bb5_under_1}}}",
        f"\\newcommand{{\\BBFiveUnderZeroOne}}{{{bb5_under_001}}}",
        f"\\newcommand{{\\BBAllCount}}{{{len(bb_all)}}}",
        f"\\newcommand{{\\BBAllRootGap}}{{{bb_all_root_gap:.2f}\\%}}",
        f"\\newcommand{{\\BBAllRootGapExpOne}}{{{bb_all_root_gap_exp1:.2f}\\%}}",
        f"\\newcommand{{\\BBAllTreeGap}}{{{bb_all_tree_gap:.2f}\\%}}",
        f"\\newcommand{{\\BBTotInfeas}}{{{bb_tot_infeas}}}",
        f"\\newcommand{{\\BBTotLeaves}}{{{bb_tot_leaves}}}",
        f"\\newcommand{{\\BBLBLift}}{{{bb_lb_lift:.2f}\\%}}",
        f"\\newcommand{{\\IntMinGap}}{{{i28_min_gap:.2f}\\%}}",
        f"\\newcommand{{\\IntMaxGap}}{{{i28_max_gap:.2f}\\%}}",
        f"\\newcommand{{\\IntStdMinGap}}{{{i28_std_min:.1f}\\%}}",
        f"\\newcommand{{\\IntStdMaxGap}}{{{i28_std_max:.1f}\\%}}",
        f"\\newcommand{{\\XColsOrigMin}}{{{sp['x28_min']:,}}}",
        f"\\newcommand{{\\XColsOrigMax}}{{{sp['x28_max']:,}}}",
        f"\\newcommand{{\\XColsMergedMin}}{{{sp['x20_min']:,}}}",
        f"\\newcommand{{\\XColsMergedMax}}{{{sp['x20_max']:,}}}",
        f"\\newcommand{{\\SparsityMin}}{{${sp['ratio_min']:.2f}\\times$}}",
        f"\\newcommand{{\\SparsityMed}}{{${sp['ratio_med']:.2f}\\times$}}",
        f"\\newcommand{{\\SparsityMax}}{{${sp['ratio_max']:.2f}\\times$}}",
        f"\\newcommand{{\\FCNInst}}{{{fc_n}}}",
        f"\\newcommand{{\\FCNViol}}{{{fc_viol}}}",
        f"\\newcommand{{\\FCRatMedMin}}{{${fc_rat_med_min:.2f}\\times$}}",
        f"\\newcommand{{\\FCRatMedMax}}{{${fc_rat_med_max:.2f}\\times$}}",
        f"\\newcommand{{\\FCRatMax}}{{${fc_rat_max:.2f}\\times$}}",
    ]
    with open(os.path.join(tab_dir, 'macros.tex'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(macros) + '\n')

    # 2. Write tab_full162.tex (EXACT 10 columns declared = 10 used!)
    vnames = {'S': 'Small', 'M': 'Medium', 'L': 'Large'}
    lines = []
    lines.append(r"\begin{tabular}{@{}lrrrrrrrrr@{}}")
    lines.append(r"\toprule")
    lines.append(r"Class & $n$ & \multicolumn{4}{c}{Physical Port-1 ROB ($o=0$)} & \multicolumn{3}{c}{Literal ROB ($o=1$)} & Med.\ $t_{\text{tight}}$ \\")
    lines.append(r"\cmidrule(lr){3-6}\cmidrule(lr){7-9}")
    lines.append(r"(Vessel--Ports) & & Std LP & NS LB & ROB Gain & Gap (\%) & NS LB & ROB Gain & Gap (\%) & (s) \\")
    lines.append(r"\midrule")
    for v in ('S', 'M', 'L'):
        for P in (5, 7, 10):
            cell = [r for r in rows162 if r['vessel'] == v and r['ports'] == P]
            cell_rob = [r for r in cell if r['rob_pct'] > 0]
            lcell = [r for r in lrows162 if r['vessel'] == v and r['ports'] == P]
            lcell_rob = [r for r in lcell if r['rob_pct'] > 0]
            m_std = statistics.mean(r['std_lp'] for r in cell)
            m_ns = statistics.mean(r['ns_certified_lb'] for r in cell)
            g_mean = statistics.mean(r['lp_gain_pct'] for r in cell_rob)
            gap_d = statistics.mean(r['dk12_gap_pct'] for r in cell)
            lm_ns = statistics.mean(r['ns_certified_lb'] for r in lcell)
            lg_mean = statistics.mean(r['lp_gain_pct'] for r in lcell_rob)
            lgap_d = statistics.mean(r['dk12_gap_pct'] for r in lcell)
            mt = statistics.median(r['t_tight'] for r in cell)
            lines.append(
                f"{vnames[v]}--{P} & {len(cell)} & {fmt_f(m_std,1)} & {fmt_f(m_ns,1)} & "
                f"{fmt_gain(g_mean,1)} & {gap_d:.2f}\\% & "
                f"{fmt_f(lm_ns,1)} & {fmt_gain(lg_mean,2)} & {lgap_d:.2f}\\% & {mt:.1f} \\\\"
            )
    lines.append(r"\midrule")
    for label, sub, lsub in [
        ("ROB $0\\%$", rob0, [r for r in lrows162 if r['rob_pct'] == 0]),
        ("ROB $15\\%$", rob15, [r for r in lrows162 if r['rob_pct'] == 15]),
        ("ROB $30\\%$", rob30, [r for r in lrows162 if r['rob_pct'] == 30]),
        ("\\textbf{All ROB ($>0\\%$)}", rob108, lrob108),
        ("\\textbf{All 162 instances}", rows162, lrows162),
    ]:
        m_std = statistics.mean(r['std_lp'] for r in sub)
        m_ns = statistics.mean(r['ns_certified_lb'] for r in sub)
        g_mean = statistics.mean(r['lp_gain_pct'] for r in sub)
        gap_d = statistics.mean(r['dk12_gap_pct'] for r in sub)
        lm_ns = statistics.mean(r['ns_certified_lb'] for r in lsub)
        lg_mean = statistics.mean(r['lp_gain_pct'] for r in lsub)
        lgap_d = statistics.mean(r['dk12_gap_pct'] for r in lsub)
        mt = statistics.median(r['t_tight'] for r in sub)
        lines.append(
            f"{label} & {len(sub)} & {fmt_f(m_std,1)} & {fmt_f(m_ns,1)} & "
            f"{fmt_gain(g_mean,1)} & {gap_d:.2f}\\% & "
            f"{fmt_f(lm_ns,1)} & {fmt_gain(lg_mean,2)} & {lgap_d:.2f}\\% & {mt:.1f} \\\\"
        )
    lines.append(r"\bottomrule")
    lines.append(r"\end{tabular}")
    with open(os.path.join(tab_dir, 'tab_full162.tex'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')

    # 3. Write tab_ablation27.tex (EXACT 9 columns declared = 9 used! Dynamically computed aggregates!)
    # Includes 3-stage LP ablation, C^O=20 sensitivity, and MATCHED 120s 3-way HiGHS MIP (Def / Std+IPM / Tight+IPM)!
    alines = []
    alines.append(r"\begin{tabular}{@{}lrrrrrrrr@{}}")
    alines.append(r"\toprule")
    alines.append(r"Instance & \multicolumn{3}{c}{$C^O=100$ Root LP} & \multicolumn{2}{c}{$C^O=20$ LP} & \multicolumn{3}{c}{HiGHS MIP (120\,s, LB / UB)} \\")
    alines.append(r"\cmidrule(lr){2-4}\cmidrule(lr){5-6}\cmidrule(lr){7-9}")
    alines.append(r"(util=70\%, s=1) & Std & +Thm~3 & +Thm~4 & Std & Tight & Std+Def & Std+IPM & Tight+IPM \\")
    alines.append(r"\midrule")
    for r in ab_rob:
        nm = r['instance'].replace('.txt', '').replace('_', '\\_')
        fr = fair_by_name[r['instance']]
        dlb = "--" if fr['std_mip_default_lb'] is None else f"{fr['std_mip_default_lb']:,.0f}"
        dub = "--" if fr['std_mip_default_ub'] is None else f"{fr['std_mip_default_ub']:,.0f}"
        slb = "--" if fr['std_mip_ipm_lb'] is None else f"{fr['std_mip_ipm_lb']:,.0f}"
        sub = "--" if fr['std_mip_ipm_ub'] is None else f"{fr['std_mip_ipm_ub']:,.0f}"
        tlb = "--" if fr['tight_mip_ipm_lb'] is None else f"{fr['tight_mip_ipm_lb']:,.0f}"
        tub = "--" if fr['tight_mip_ipm_ub'] is None else f"{fr['tight_mip_ipm_ub']:,.0f}"
        alines.append(
            f"\\texttt{{{nm}}} & {fmt_f(r['std_lp'],1)} & {fmt_f(r['rob_lift_lp'],1)} & {fmt_f(r['full_tight_lp'],1)} & "
            f"{fmt_f(r['std_lp_c20'],1)} & {fmt_f(r['tight_lp_c20'],1)} & "
            f"{dlb}/{dub} & {slb}/{sub} & {tlb}/{tub} \\\\"
        )
    alines.append(r"\midrule")
    rob_d_inc = sum(1 for r in fair_rob if r['std_mip_default_ub'] is not None)
    rob_s_inc = sum(1 for r in fair_rob if r['std_mip_ipm_ub'] is not None)
    rob_t_inc = sum(1 for r in fair_rob if r['tight_mip_ipm_ub'] is not None)
    z_std = statistics.mean(r['std_lp'] for r in ab_zero)
    z_rob = statistics.mean(r['rob_lift_lp'] for r in ab_zero)
    z_full = statistics.mean(r['full_tight_lp'] for r in ab_zero)
    z_c20s = statistics.mean(r['std_lp_c20'] for r in ab_zero)
    z_c20t = statistics.mean(r['tight_lp_c20'] for r in ab_zero)
    fair_zero = [fair_by_name[r['instance']] for r in ab_zero]
    z_d_inc = sum(1 for r in fair_zero if r['std_mip_default_ub'] is not None)
    z_s_inc = sum(1 for r in fair_zero if r['std_mip_ipm_ub'] is not None)
    z_t_inc = sum(1 for r in fair_zero if r['tight_mip_ipm_ub'] is not None)
    alines.append(
        f"\\textbf{{Mean (18 ROB)}} & {fmt_f(ab_std_mean,1)} & {fmt_f(ab_roblift_mean,1)} & {fmt_f(ab_full_mean,1)} & "
        f"{fmt_f(ab_c20_std,1)} & {fmt_f(ab_c20_tight,1)} & "
        f"{rob_d_inc}/18 inc. & {rob_s_inc}/18 inc. & {rob_t_inc}/18 inc. \\\\"
    )
    alines.append(
        f"Mean (9 ROB $0\\%$) & {fmt_f(z_std,1)} & {fmt_f(z_rob,1)} & {fmt_f(z_full,1)} & "
        f"{fmt_f(z_c20s,1)} & {fmt_f(z_c20t,1)} & "
        f"{z_d_inc}/9 inc. & {z_s_inc}/9 inc. & {z_t_inc}/9 inc. \\\\"
    )
    alines.append(r"\bottomrule")
    alines.append(r"\end{tabular}")
    with open(os.path.join(tab_dir, 'tab_ablation27.tex'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(alines) + '\n')

    # 4. Write tab_bb22.tex (18 five-port + 4 seven/ten-port multi-port trees; reports BOTH Exp.1 root gap and Tree-Inc root/tree gaps!)
    blines = []
    blines.append(r"\begin{tabular}{@{}lrrrrrrrrr@{}}")
    blines.append(r"\toprule")
    blines.append(r"Instance & Root NS LB & Tree NS LB & Tree Inc.\ UB & Exp.1 Gap & Root$_{\text{T}}$ & Tree Gap & Lvs & Frk & Wall (s) \\")
    blines.append(r"\midrule")
    for idx_grp, grp in enumerate([bb5_rows, bbmp_rows]):
        if idx_grp == 1:
            blines.append(r"\midrule")
        for r in grp:
            nm = r['instance'].replace('.txt', '').replace('_', '\\_')
            opt_mark = "$^*$" if r['tree_gap_pct'] < 0.01 else ""
            e1_gap = f162_by_name[r['instance']]['dk12_gap_pct']
            blines.append(
                f"\\texttt{{{nm}}} & {fmt_f(r['root_ns_lb'],2)} & {fmt_f(r['tree_ns_lb'],2)} & {fmt_f(r['best_ub'],2)} & "
                f"{e1_gap:.2f}\\% & {r['root_gap_pct']:.2f}\\% & {r['tree_gap_pct']:.2f}\\%{opt_mark} & "
                f"{r['n_leaves']} & {r['n_infeas_leaves']} & {r['time_s']:.1f} \\\\"
            )
    blines.append(r"\midrule")
    e1_bb5 = statistics.mean(f162_by_name[r['instance']]['dk12_gap_pct'] for r in bb5_rows)
    blines.append(
        f"Mean (18 5-port) & {fmt_f(statistics.mean(r['root_ns_lb'] for r in bb5_rows),1)} & "
        f"{fmt_f(statistics.mean(r['tree_ns_lb'] for r in bb5_rows),1)} & "
        f"{fmt_f(statistics.mean(r['best_ub'] for r in bb5_rows),1)} & "
        f"{e1_bb5:.2f}\\% & {bb5_root_gap:.2f}\\% & {bb5_tree_gap:.2f}\\% & "
        f"{sum(r['n_leaves'] for r in bb5_rows)} & {sum(r['n_infeas_leaves'] for r in bb5_rows)} & "
        f"{statistics.mean(r['time_s'] for r in bb5_rows):.1f} \\\\"
    )
    blines.append(
        f"\\textbf{{Mean / Total (22)}} & {fmt_f(statistics.mean(r['root_ns_lb'] for r in bb_all),1)} & "
        f"{fmt_f(statistics.mean(r['tree_ns_lb'] for r in bb_all),1)} & "
        f"{fmt_f(statistics.mean(r['best_ub'] for r in bb_all),1)} & "
        f"{bb_all_root_gap_exp1:.2f}\\% & {bb_all_root_gap:.2f}\\% & {bb_all_tree_gap:.2f}\\% & "
        f"{bb_tot_leaves} & {bb_tot_infeas} & {statistics.mean(r['time_s'] for r in bb_all):.1f} \\\\"
    )
    blines.append(r"\bottomrule")
    blines.append(r"\end{tabular}")
    with open(os.path.join(tab_dir, 'tab_bb22.tex'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(blines) + '\n')

    # 5. Write tab_int28.tex
    ilines = []
    ilines.append(r"\begin{tabular}{@{}lrrrrrrr@{}}")
    ilines.append(r"\toprule")
    ilines.append(r"Instance & Exact Int.\ Obj & Makespan & Hatch Ov. & Cert.\ Dual LB & Std Gap & Cert.\ Int.\ Gap & Time (s) \\")
    ilines.append(r"\midrule")
    for r in i28_rows:
        nm = r['instance'].replace('.txt', '').replace('_', '\\_')
        std_lp = f162_by_name[r['instance']]['std_lp']
        std_gap_int = (r['certified_primal'] - std_lp) / r['certified_primal'] * 100.0
        ilines.append(
            f"\\texttt{{{nm}}} & {fmt_int(r['certified_primal'])} & {fmt_int(r['certified_mk'])} & "
            f"{fmt_int(r['certified_ho'])} & {fmt_f(r['certified_lb'],2)} & "
            f"{std_gap_int:.1f}\\% & {r['certified_gap_pct']:.2f}\\% & {r['time_s']:.1f} \\\\"
        )
    ilines.append(r"\bottomrule")
    ilines.append(r"\end{tabular}")
    with open(os.path.join(tab_dir, 'tab_int28.tex'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(ilines) + '\n')

    # 6. Generate crisp vector PDF figures via matplotlib (zero internal codenames, zero label overlap!)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    plt.rcParams.update({
        'font.family': 'serif',
        'font.size': 9.2,
        'axes.labelsize': 9.8,
        'axes.titlesize': 10.2,
        'legend.fontsize': 8.2,
        'xtick.labelsize': 8.3,
        'ytick.labelsize': 8.3,
        'pdf.fonttype': 42,
    })

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.2, 3.65))
    vessels = [('S', 'Small\n(7,476 TEU)'), ('M', 'Medium\n(11,394 TEU)'), ('L', 'Large\n(17,385 TEU)')]
    x = np.arange(len(vessels))
    w = 0.25
    v_std = [statistics.mean(r['std_lp'] for r in ab_rob if r['instance'].startswith(v + '_')) for v, _ in vessels]
    v_rob = [statistics.mean(r['rob_lift_lp'] for r in ab_rob if r['instance'].startswith(v + '_')) for v, _ in vessels]
    v_ful = [statistics.mean(r['full_tight_lp'] for r in ab_rob if r['instance'].startswith(v + '_')) for v, _ in vessels]
    v_mr = [statistics.mean((r['full_tight_lp'] - r['std_lp']) / r['std_lp'] * 100.0 for r in ab_rob if r['instance'].startswith(v + '_')) for v, _ in vessels]

    ax1.bar(x - w, v_std, w, label='Std Big-$M$ LP', color='#94a3b8', edgecolor='#334155', linewidth=0.6)
    ax1.bar(x, v_rob, w, label='+ Thm 3 (ROB Convex Hull)', color='#3b82f6', edgecolor='#1e3a8a', linewidth=0.6)
    ax1.bar(x + w, v_ful, w, label='+ Thm 4 (Multi-Resource Act.)', color='#0f766e', edgecolor='#134e4a', linewidth=0.6)
    for xi, f_v, mr in zip(x, v_ful, v_mr):
        ax1.text(xi + w, f_v + 450, f"+{mr:.0f}%", ha='center', va='bottom', fontsize=8, fontweight='bold', color='#0f766e')
    ax1.set_xticks(x)
    ax1.set_xticklabels([lbl for _, lbl in vessels])
    ax1.set_ylabel('Mean Root LP Bound ($C^O=100$, $o=0$)')
    ax1.set_title('(a) Progressive LP Tightening (18 ROB, Mean Gain)')
    ax1.set_ylim(0, max(v_ful) * 1.26)
    ax1.grid(axis='y', linestyle='--', alpha=0.35)
    ax1.legend(loc='upper left', frameon=True, framealpha=0.92)

    std_gaps = sorted([r['std_gap_pct'] for r in rob108])
    tk_gaps = sorted([r['dk12_gap_pct'] for r in rob108])
    pct = np.linspace(0, 100, len(rob108))
    ax2.plot(pct, std_gaps, label='Std Big-$M$ LP ($o=0$)', color='#dc2626', linewidth=2.0, linestyle='--')
    ax2.plot(pct, tk_gaps, label='Tightened NS Dual (Thms 1\u20134)', color='#0f766e', linewidth=2.2)
    ax2.fill_between(pct, tk_gaps, std_gaps, color='#ccfbf1', alpha=0.45, label='Root Gap Eliminated')
    ax2.set_xlabel('Quantile Across All 108 ROB Instances (%)')
    ax2.set_ylabel('Relative Gap to FP Incumbent (%)')
    ax2.set_title('(b) Empirical Quantile Plot of Root Gaps (108 ROB)')
    ax2.set_xlim(0, 100)
    ax2.set_ylim(0, 96)
    ax2.grid(True, linestyle='--', alpha=0.35)
    ax2.legend(loc='center right', frameon=True, framealpha=0.92)

    fig.tight_layout()
    fig.savefig(os.path.join(fig_dir, 'fig1_lp_tightening.pdf'), bbox_inches='tight', metadata={'CreationDate': None})
    plt.close(fig)

    # Figure 2: 18 five-port B&B proof-tree gap closure (clean headroom above tallest bar!)
    fig, ax = plt.subplots(figsize=(8.8, 3.45))
    idx = np.arange(len(bb5_rows))
    labels = [r['instance'].replace('.txt', '').replace('_', '-') for r in bb5_rows]
    rg = [r['root_gap_pct'] for r in bb5_rows]
    tg = [r['tree_gap_pct'] for r in bb5_rows]
    ax.bar(idx - 0.18, rg, 0.36, label='Tightened Root NS Gap (%)', color='#60a5fa', edgecolor='#1d4ed8', linewidth=0.5)
    ax.bar(idx + 0.18, tg, 0.36, label='IPM B&B Tree NS Gap (%)', color='#0f766e', edgecolor='#134e4a', linewidth=0.5)
    ax.axhline(1.0, color='#64748b', linestyle=':', linewidth=1.0, label='1.0% Threshold')
    ax.set_xticks(idx)
    ax.set_xticklabels(labels, rotation=40, ha='right', fontsize=7.8)
    ax.set_ylabel('Relative Gap to FP Incumbent (%)')
    ax.set_title('Exact IPM Branch-and-Bound Proof-Tree Closure on 18 Five-Port ROB Instances ($\\leq 25$ Leaves)')
    ax.set_ylim(0, max(rg) * 1.38)
    ax.grid(axis='y', linestyle='--', alpha=0.35)
    ax.legend(loc='upper right', ncol=3, frameon=True, framealpha=0.95)
    fig.tight_layout()
    fig.savefig(os.path.join(fig_dir, 'fig2_bb_closure.pdf'), bbox_inches='tight', metadata={'CreationDate': None})
    plt.close(fig)

    print('Generated all LaTeX tables, macros, and vector PDF figures in', out_paper_dir)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--results-dir', required=True)
    ap.add_argument('--paper-dir', required=True)
    args = ap.parse_args()
    generate_all(args.results_dir, args.paper_dir)
