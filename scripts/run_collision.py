#!/usr/bin/env python3
"""Run the VBF scan: for each collision, for each CSV point, get the cross section.

Structure:
    for each collision:
        generate + output  (ONCE)
        for each CSV row:
            reset card -> apply point -> launch -> parse cross section
        write the results CSV

Outputs (written into output/):
    {csv_stem}_{colname}.csv          <- results, with the XS column filled
    {csv_stem}_{colname}_output.log   <- full mg5 stdout for that collision
"""
import csv
import re
import shutil
import subprocess
import sys
from pathlib import Path

# import card helper
sys.path.insert(0, str(Path(__file__).resolve().parent))
from edit_param_card import apply_point

MADGRAPH_BIN = "/Users/mario/Software/MadGraph/MG5_aMC_v3_8_1/bin/mg5_aMC"
MODEL_DIR    = "/Users/mario/Documents/VBF/models/DMsimp_s_spin0"   # UFO model
CSV_PATH     = "/Users/mario/Documents/VBF/model_param_csvs/EspacioDeParametros_filled.csv"
WORKSPACE    = Path(__file__).resolve().parent.parent

# Collision = (process string, short name used for the output dir)
COLLISION_1 = ("p p > y0 j j QCD=0 QED=2 $$ w+ w- / a z h, y0 > xd xd~", "w_fusion")
COLLISION_2 = ("p p > y0 j j QCD=0 QED=2 $$ z / a w+ w- g, y0 > xd xd~", "z_fusion")
COLLISION_3 = ("p p > y0 j j QCD=2 QED=0 $$ g / a z w+ w-, y0 > xd xd~", "g_fusion")
collisions = [COLLISION_1, COLLISION_2, COLLISION_3]

NEVENTS = 1000

# Columns written to the results CSV (mirror the input CSV columns).
OUT_HEADER = ["g_Y0_(W,Z,g)", "g_Y0_X", "MY0 [GeV]", "MX [GeV]", "XS [pb]"]


def run_mg5(commands, log_path=None):
    """Run mg5, writing its stdout to `log_path` (not the console)."""
    proc = subprocess.Popen(
        [MADGRAPH_BIN],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,   # merge stderr into stdout so nothing is lost
        text=True, cwd=str(WORKSPACE),
    )
    proc.stdin.write(commands)
    proc.stdin.close()

    lf = open(log_path, "a") if log_path else None
    collected = []
    try:
        for line in proc.stdout:
            collected.append(line)          # keep for parsing
            if lf:
                lf.write(line)              # log only (console stays clean)
    finally:
        if lf:
            lf.close()

    proc.stdout.close()
    proc.wait()
    out = "".join(collected)
    if proc.returncode != 0:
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
    """Return (cross_section_pb, error_pb) from mg5 stdout, or (None, None)."""
    m = re.search(r"Cross-section\s*:\s*([+\-\d.eE]+)\s*\+-\s*([+\-\d.eE]+)", text)
    if not m:
        return None, None
    return float(m.group(1)), float(m.group(2))


def read_points(csv_path):
    """Yield (g_wzg, g_x, my0, mx) for each row of the filled CSV."""
    with open(csv_path) as f:
        reader = csv.reader(f)
        next(reader, None)                 # skip header
        for row in reader:
            if not row or not row[0].strip():
                continue
            g_wzg = float(row[0].replace(",", "."))   # safety for "0,5"
            g_x   = float(row[1])
            my0   = float(row[2])
            mx    = float(row[3])
            yield g_wzg, g_x, my0, mx


def write_results_csv(path, results):
    """Write the results (g_wzg, g_x, my0, mx, xs) to a CSV with XS filled."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(OUT_HEADER)
        for g_wzg, g_x, my0, mx, xs in results:
            w.writerow([g_wzg, g_x, my0, mx, ("" if xs is None else f"{xs:.6e}")])


def main():
    (WORKSPACE / "output").mkdir(exist_ok=True)
    csv_stem = Path(CSV_PATH).stem                 # e.g. "EspacioDeParametros_filled"
    points = list(read_points(CSV_PATH))           # read all points once

    for collision in collisions:
        colstring, colname = collision
        output_dir = f"output/{colname}_run"
        log_path = WORKSPACE / "output" / f"{csv_stem}_{colname}_output.log"
        out_csv  = WORKSPACE / "output" / f"{csv_stem}_{colname}.csv"

        log_path.write_text("")                    # clear any previous log

        # 1) generate + output ONCE for this collision.
        setup = (
            f"import model {MODEL_DIR}\n"
            f"generate {colstring}\n"
            f"output {output_dir}\n"
            "exit\n"
        )
        run_mg5(setup, log_path=log_path)

        card_dir = WORKSPACE / output_dir / "Cards"
        card = card_dir / "param_card.dat"

        # 2) loop over the parameter points.
        results = []
        for i, (g_wzg, g_x, my0, mx) in enumerate(points, 1):

            print(f"[{colname}] {i}/{len(points)}  MY0={my0:g}  MX={mx:g}  g={g_wzg:g}", flush=True)

            shutil.copy(card_dir / "param_card_default.dat", card)   # reset card
            apply_point(str(card), g_wzg=g_wzg, g_x=g_x, my0=my0, mx=mx)
            set_nevents(card_dir / "run_card.dat", NEVENTS)

            # 3) run the collision (stdout goes to the log file only).
            out = run_mg5(f"launch {output_dir} -f -s parton\nexit\n", log_path=log_path)

            # 4) parse the cross section.
            xs, err = parse_xsec(out)
            results.append((g_wzg, g_x, my0, mx, xs))
            if xs is not None:
                print(f"\n>>> [{colname}] MY0={my0:g} MX={mx:g} g={g_wzg:g}: "
                      f"seccion eficaz = {xs:.5e} +- {err:.5e} pb")
            else:
                print(f"\n>>> [{colname}] MY0={my0:g} MX={mx:g}: "
                      "could not find cross section in output")

        # 5) save results to the collision CSV.
        write_results_csv(out_csv, results)
        print(f"\n>>> wrote {len(results)} results to {out_csv}")


if __name__ == "__main__":
    main()
