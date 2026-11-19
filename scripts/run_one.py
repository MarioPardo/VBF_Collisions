#!/usr/bin/env python3

import re
import subprocess
import sys
from pathlib import Path

# import card helper
sys.path.insert(0, str(Path(__file__).resolve().parent))
from edit_param_card import apply_point

# CONFIG
MADGRAPH_BIN = "/Users/mario/Software/MadGraph/MG5_aMC_v3_8_1/bin/mg5_aMC"
MODEL_DIR    = "/Users/mario/Documents/VBF/models/DMsimp_s_spin0"  # UFO model
COLLISION    = "p p > xd xd~ j j QCD=0"   # the process (VBF DM production)
    #generate p p > y0 j j QCD=0 QED=2 $$ w+ w- / a z h, y0 > xd xd~
                                            # no w+ w- in s channel, horizontal
                                          #this varies  
                                 #QCD=0 QED=2               #w+ w-/ a z h
                                 #QCD=0 QED=2               #z+ /a w+ w- g
                                 #QCD=2 QED=0               #g / a z w+ w-


COLLISION_1 = "p p > y0 j j QCD=0 QED=2 $$ w+ w- / a z h, y0 > xd xd~"   # W fusion only
COLLISION_2 = "p p > y0 j j QCD=0 QED=2 $$ z / a w+ w- g, y0 > xd xd~"      # Z fusion only
COLLISION_3 = "p p > y0 j j QCD=2 QED=0 $$ g / a z w+ w-, y0 > xd xd~"      # gluon fusion only

                                             # no a,z,h in t channel, left vertical channel


OUTPUT_DIR   = "single_run"               # where mg5 writes the process
NEVENTS      = 10                       # lower = faster, higher = smaller error

# PHYSICS PARAMS
G_WZG = 1.0     # g_Y0_(W,Z,g)  -> gSg, gSb, gSw
G_X   = 1.0     # g_Y0_X        -> gSXd
MY0   = 100.0   # mediator mass [GeV]
MX    = 10.0    # DM mass       [GeV]
# ------------------------------------------------------

WORKSPACE = Path(__file__).resolve().parent.parent   # /Users/mario/Documents/VBF


def run_mg5(commands):
    # Stream mg5 output line-by-line (so you SEE progress live), while also
    # collecting it so we can parse the cross section afterwards.
    proc = subprocess.Popen(
        [MADGRAPH_BIN],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,   # merge stderr into stdout so nothing is lost
        text=True, cwd=str(WORKSPACE),
    )
    proc.stdin.write(commands)
    proc.stdin.close()

    collected = []
    for line in proc.stdout:
        print(line, end="", flush=True)   # live console output
        collected.append(line)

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


def main():
    # 1) Start MadGraph: load model, declare collision, write the process dir.
    setup = (
        f"import model {MODEL_DIR}\n"
        f"generate {COLLISION_2}\n"   # switch _1 / _2 / _3 to choose the channel
        f"output {OUTPUT_DIR}\n"
        "exit\n"
    )
    run_mg5(setup)

    # 2) "Take in masses": write our couplings + masses into the card.
    card = WORKSPACE / OUTPUT_DIR / "Cards" / "param_card.dat"
    apply_point(str(card), g_wzg=G_WZG, g_x=G_X, my0=MY0, mx=MX)

    # (optional) speed up the first test.
    set_nevents(WORKSPACE / OUTPUT_DIR / "Cards" / "run_card.dat", NEVENTS)

    # 3) Run the collision (parton level, non-interactive).
    out = run_mg5(f"launch {OUTPUT_DIR} -f -s parton\nexit\n")

    # 4) Parse and print the cross section.
    m = re.search(r"Cross-section\s*:\s*([+\-\d.eE]+)\s*\+-\s*([+\-\d.eE]+)", out)
    if m:
        xs, err = float(m.group(1)), float(m.group(2))
        print(f"\n>>> seccion eficaz = {xs:.5e} +- {err:.5e} pb")
    else:
        print("\n>>> could not find 'Cross-section' in the mg5 output")


if __name__ == "__main__":
    main()
