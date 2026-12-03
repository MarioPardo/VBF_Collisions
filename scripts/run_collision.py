#!/usr/bin/env python3
"""Run the VBF scan with regen/reweight logic.

Rule:
    * if MY0 or MX changed since the previous point -> regen (full launch)
    * otherwise (only the g_Y0_(W,Z,g) coupling changed) -> reweight

Points are sorted by (MY0, MX, g) so g-only changes are adjacent; the results
CSV is written back in the ORIGINAL CSV row order.

Outputs (written into output/<colname>/):
    {csv_stem}_{colname}.csv          <- results, XS column filled
    {csv_stem}_{colname}_output.log   <- summary log (per-point results)
    graphs/                           <- heatmaps (written by graph.py)
"""
import csv
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

# import card helper
sys.path.insert(0, str(Path(__file__).resolve().parent))
from edit_param_card import apply_point, set_auto_width

MADGRAPH_BIN = "/Users/mario/Software/MadGraph/MG5_aMC_v3_8_1/bin/mg5_aMC"
MODEL_DIR    = "/Users/mario/Documents/VBF/models/DMsimp_s_spin0"   # UFO model
CSV_PATH     = "/Users/mario/Documents/VBF/model_param_csvs/EspacioDeParametros.csv"
WORKSPACE    = Path(__file__).resolve().parent.parent

# Collision = (process string, short name used for the output dir)
COLLISION_1 = ("p p > y0 j j QCD=0 QED=2 $$ w+ w- / a z h, y0 > xd xd~", "w_fusion")
COLLISION_2 = ("p p > y0 j j QCD=0 QED=2 $$ z / a w+ w- g, y0 > xd xd~", "z_fusion")
COLLISION_3 = ("p p > y0 j j QCD=2 QED=0 $$ g / a z w+ w-, y0 > xd xd~", "g_fusion")
collisions = [COLLISION_1, COLLISION_2, COLLISION_3]

NEVENTS = 1000
OUT_HEADER = ["g_Y0_(W,Z,g)", "g_Y0_X", "MY0 [GeV]", "MX [GeV]", "XS [pb]"]


# --------------------------------------------------------------------------- #
# mg5 / madevent helpers
# --------------------------------------------------------------------------- #
def run_mg5(commands):
    """Run mg5, capture its stdout (for parsing), and return it as text.

    Output is held in memory only (never written to disk), then discarded.
    """
    proc = subprocess.Popen(
        [MADGRAPH_BIN],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, cwd=str(WORKSPACE),
    )
    proc.stdin.write(commands)
    proc.stdin.close()

    collected = []
    for line in proc.stdout:
        collected.append(line)

    proc.stdout.close()
    proc.wait()
    out = "".join(collected)
    if proc.returncode != 0:
        print(out, file=sys.stderr)   # show the error since we don't log it
        raise SystemExit(proc.returncode)
    return out


def set_nevents(path, nevents):
    text = path.read_text()
    lines = []
    for line in text.splitlines():
        if "= nevents" in line:
            line = re.sub(r"^\s*\d+", str(nevents), line)
        lines.append(line)
    path.write_text("\n".join(lines) + "\n")


def parse_xsec(text):
    """Cross section from a launch: 'Cross-section : X +- Y pb'."""
    m = re.search(r"Cross-section\s*:\s*([+\-\d.eE]+)\s*\+-\s*([+\-\d.eE]+)", text)
    if not m:
        return None, None
    return float(m.group(1)), float(m.group(2))


# --------------------------------------------------------------------------- #
# reweight helpers
# --------------------------------------------------------------------------- #
def write_reweight_card(path, g_wzg, g_x, my0, mx):
    """Write Cards/reweight_card.dat with one 'launch' + set block."""
    path.write_text(
        "launch\n"
        f" set DMINPUTS 18 {g_wzg}\n"   # gSg
        f" set DMINPUTS 22 {g_wzg}\n"   # gSb
        f" set DMINPUTS 24 {g_wzg}\n"   # gSw
        f" set DMINPUTS 3 {g_x}\n"      # gSXd
        f" set MASS 52 {mx}\n"          # MXd
        f" set MASS 54 {my0}\n"         # MY0
    )


def run_reweight(proc_dir, run_name):
    """Run the reweight module non-interactively; return its stdout text."""
    cmd = [
        sys.executable,
        str(proc_dir / "bin" / "internal" / "madevent_interface.py"),
        "--web", "reweight", run_name, "-from_cards",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, cwd=str(proc_dir))
    collected = []
    for line in proc.stdout:
        collected.append(line)
    proc.wait()
    out = "".join(collected)
    if proc.returncode != 0:
        print(out, file=sys.stderr)   # show the error since we don't log it
        raise SystemExit(proc.returncode)
    return out


def parse_reweight_xsec(text):
    """Cross section from reweight: 'new cross-section is ... : X pb (indicative error: Y pb)'."""
    m = re.search(r"new cross-section is[^:]*:\s*([+\-\d.eE]+)\s*pb \(indicative error:\s*([+\-\d.eE]+)\s*pb\)", text)
    if not m:
        return None, None
    return float(m.group(1)), float(m.group(2))


# --------------------------------------------------------------------------- #
# CSV helpers
# --------------------------------------------------------------------------- #
def read_points(csv_path):
    """Yield (idx, g_wzg, g_x, my0, mx) for each row of the filled CSV."""
    with open(csv_path) as f:
        reader = csv.reader(f)
        next(reader, None)                 # skip header
        for idx, row in enumerate(reader):
            if not row or not row[0].strip():
                continue
            yield (idx,
                   float(row[0].replace(",", ".")),
                   float(row[1]),
                   float(row[2]),
                   float(row[3]))


def write_results_csv(path, points, results):
    """Write results back in the ORIGINAL row order."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(OUT_HEADER)
        for idx, g_wzg, g_x, my0, mx in points:
            xs = results.get(idx)
            w.writerow([g_wzg, g_x, my0, mx, ("" if xs is None else f"{xs:.6e}")])


def load_existing_results(csv_path):
    """Read an existing results CSV -> {idx: xs} for the points already done."""
    if not csv_path.exists():
        return {}
    results = {}
    with open(csv_path) as f:
        reader = csv.reader(f)
        next(reader, None)                 # skip header
        for idx, row in enumerate(reader):
            if len(row) >= 5 and row[4].strip():
                try:
                    results[idx] = float(row[4])
                except ValueError:
                    pass
    return results


def latest_run(proc_dir):
    """Return the name of the most recent Events/run_NN directory."""
    events = proc_dir / "Events"
    if not events.exists():
        return None
    runs = [d.name for d in events.iterdir() if d.is_dir() and d.name.startswith("run_")]
    if not runs:
        return None
    runs.sort(key=lambda s: int(s.split("_")[1]))
    return runs[-1]


def cleanup_old_runs(proc_dir):
    """Delete old Events/run_NN dirs, keeping only the latest (needed for reweight).

    Prevents the run directories (which hold event files) from accumulating on
    disk across hundreds of launches.
    """
    events = proc_dir / "Events"
    if not events.exists():
        return
    runs = sorted([d for d in events.iterdir()
                   if d.is_dir() and d.name.startswith("run_")],
                  key=lambda d: int(d.name.split("_")[1]))
    for d in runs[:-1]:                       # all but the latest
        shutil.rmtree(d, ignore_errors=True)


def emit(log_file, msg):
    """Print to the console and append to the summary log file."""
    print(msg, flush=True)
    if log_file:
        log_file.write(msg + "\n")
        log_file.flush()


# --------------------------------------------------------------------------- #
# main loop
# --------------------------------------------------------------------------- #
def main():
    start_total = time.time()
    (WORKSPACE / "output").mkdir(exist_ok=True)
    csv_stem = Path(CSV_PATH).stem
    points = list(read_points(CSV_PATH))                                   # original order
    # sort by (MY0, MX, g) so that g-only changes sit next to each other
    points_sorted = sorted(points, key=lambda p: (p[3], p[4], p[1]))

    for collision in collisions:
        colstring, colname = collision
        output_dir = f"output/{colname}_run"
        proc_dir = WORKSPACE / output_dir

        # per-reaction output folder: output/<colname>/
        reaction_dir = WORKSPACE / "output" / colname
        reaction_dir.mkdir(parents=True, exist_ok=True)
        out_csv  = reaction_dir / f"{csv_stem}_{colname}.csv"
        log_file = open(reaction_dir / f"{csv_stem}_{colname}_output.log", "a")

        try:
            # ---- resume: load points already done ----
            results = load_existing_results(out_csv)
            if len(results) >= len(points):
                emit(log_file, f">>> [{colname}] already complete ({len(results)}/{len(points)}), skipping")
                continue

            # 1) generate + output if the process dir doesn't exist yet.
            if not proc_dir.exists():
                setup = (
                    f"import model {MODEL_DIR}\n"
                    f"generate {colstring}\n"
                    f"output {output_dir}\n"
                    "exit\n"
                )
                run_mg5(setup)

            card_dir = proc_dir / "Cards"
            card = card_dir / "param_card.dat"

            set_auto_width(card_dir / "param_card_default.dat")

            last_my0 = last_mx = None

            for i, (idx, g, g_x, my0, mx) in enumerate(points_sorted, 1):
                if idx in results:
                    emit(log_file, f"[{colname}] {i}/{len(points_sorted)}  already done, skipping")
                    continue

                t_point = time.time()
                emit(log_file, f"[{colname}] {i}/{len(points_sorted)}  MY0={my0:g}  MX={mx:g}  g={g:g}")

                if my0 != last_my0 or mx != last_mx:
                    # ---------- REGEN: full launch ----------
                    shutil.copy(card_dir / "param_card_default.dat", card)   # reset card
                    apply_point(str(card), g_wzg=g, g_x=g_x, my0=my0, mx=mx)
                    set_nevents(card_dir / "run_card.dat", NEVENTS)
                    out = run_mg5(f"launch {output_dir} -f -s parton\nexit\n")
                    xs, err = parse_xsec(out)
                    cleanup_old_runs(proc_dir)
                    last_my0, last_mx = my0, mx
                else:
                    # ---------- REWEIGHT: only g changed ----------
                    ref_run = latest_run(proc_dir)
                    if ref_run is None:
                        xs = None   # no reference run yet -> fall back to launch below
                    else:
                        write_reweight_card(card_dir / "reweight_card.dat", g, g_x, my0, mx)
                        out = run_reweight(proc_dir, ref_run)
                        xs, err = parse_reweight_xsec(out)
                    if xs is None:
                        # safety net: reweight produced nothing -> full launch
                        emit(log_file, "   reweight returned no cross section -> falling back to launch")
                        shutil.copy(card_dir / "param_card_default.dat", card)
                        apply_point(str(card), g_wzg=g, g_x=g_x, my0=my0, mx=mx)
                        set_nevents(card_dir / "run_card.dat", NEVENTS)
                        out = run_mg5(f"launch {output_dir} -f -s parton\nexit\n")
                        xs, err = parse_xsec(out)
                        cleanup_old_runs(proc_dir)

                results[idx] = xs
                dt = time.time() - t_point
                if xs is not None:
                    emit(log_file, f"   seccion eficaz = {xs:.5e} +- {err:.5e} pb   [{dt:.1f}s]")
                else:
                    emit(log_file, f"   no cross section found   [{dt:.1f}s]")

                # save progress after EVERY point (crash-safe resume)
                write_results_csv(out_csv, points, results)

            # Collision finished -> free the compiled process dir (the CSV already
            # holds all results; nothing else is needed anymore).
            done = sum(1 for v in results.values() if v is not None)
            if done >= len(points):
                shutil.rmtree(proc_dir, ignore_errors=True)
                emit(log_file, f">>> [{colname}] complete ({done}/{len(points)}), freed {proc_dir}")
            else:
                emit(log_file, f">>> [{colname}] incomplete ({done}/{len(points)}), keeping {proc_dir} for resume")
        finally:
            log_file.close()

    dt = time.time() - start_total
    print(f"\n>>> TOTAL elapsed: {dt/60:.1f} min ({dt/3600:.2f} h)")


if __name__ == "__main__":
    main()
