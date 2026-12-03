#!/usr/bin/env python3
"""Edit a MadGraph param_card.dat in place (token-based, block-aware).

Why "block-aware"?  The same index appears in several blocks, e.g. index 3 is:
    SMINPUTS 3  -> aS (strong coupling)
    MASS     3  -> MS (strange quark mass)
    DMINPUTS 3  -> gSXd (our Y0-X coupling)
    YUKAWA   3  -> yms
So we track which "Block ..." we are inside and only touch the right one.

Mapping used here (DMsimp_s_spin0, Dirac DM = Xd):
    g_Y0_(W,Z,g) -> DMINPUTS 24 (gSw), 22 (gSb), 18 (gSg)   [all set equal]
    g_Y0_X       -> DMINPUTS 3  (gSXd)
    MX           -> MASS 52     (MXd)
    MY0          -> MASS 54     (MY0)
    WY0 (width)  -> DECAY 54
"""
import re

# Which (block, index) slots each physical quantity maps to.
SLOTS = {
    "g_wzg": [("DMINPUTS", 24), ("DMINPUTS", 22), ("DMINPUTS", 18)],
    "g_x":   [("DMINPUTS", 3)],
    "mx":    [("MASS", 52)],
    "my0":   [("MASS", 54)],
    "wy0":   [("DECAY", 54)],
}


def _fmt(value):
    """Format a param value for the card: numbers scientific, strings as-is."""
    return value if isinstance(value, str) else f"{value:e}"


def set_value(lines, block, index, value):
    """Replace the value of `index` inside `block` (list of lines, in place).

    `value` may be a number or a string (e.g. "auto").
    """
    block = block.upper()
    current = None
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue

        # "Block NAME" -> switch current block.
        m = re.match(r"^Block\s+(\S+)", s)
        if m:
            current = m.group(1).upper()
            continue

        # DECAY has no "Block DECAY" header; each line is "DECAY <pdg> <width>".
        if s.upper().startswith("DECAY"):
            current = "DECAY"
            toks = s.split()                      # ['DECAY', '54', '1.0e+01', ...]
            if block == "DECAY" and len(toks) >= 3 and toks[1] == str(index):
                toks[2] = _fmt(value)
                lines[i] = "DECAY " + " ".join(toks[1:]) + "\n"
            continue

        # Ordinary parameter lines: "index value # comment".
        if current == block:
            toks = s.split()
            if len(toks) >= 2 and toks[0] == str(index):
                comment = ""
                if "#" in s:
                    comment = " # " + s.split("#", 1)[1].strip()
                lines[i] = f"  {index} {_fmt(value)}{comment}\n"


def apply_point(path, g_wzg=1.0, g_x=1.0, my0=100.0, mx=10.0, wy0=None):
    """Set all the couplings/masses for one CSV point in a param_card.dat."""
    with open(path) as f:
        lines = f.readlines()

    set_value(lines, "DMINPUTS", 18, g_wzg)  # gSg
    set_value(lines, "DMINPUTS", 22, g_wzg)  # gSb
    set_value(lines, "DMINPUTS", 24, g_wzg)  # gSw
    set_value(lines, "DMINPUTS", 3,  g_x)    # gSXd
    set_value(lines, "MASS", 52, mx)         # MXd
    set_value(lines, "MASS", 54, my0)        # MY0
    if wy0 is not None:
        set_value(lines, "DECAY", 54, wy0)   # WY0

    with open(path, "w") as f:
        f.writelines(lines)


def set_paramcard_param(path, block, index, value):
    """Set `index` in `block` to `value` in a param_card file (reusable helper)."""
    with open(path) as f:
        lines = f.readlines()
    set_value(lines, block, index, value)
    with open(path, "w") as f:
        f.writelines(lines)


def set_auto_width(path, pdg=54):
    """Set 'DECAY <pdg>' to 'auto' so MadGraph computes that width itself."""
    set_paramcard_param(path, "DECAY", pdg, "auto")


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 6:
        print("usage: edit_param_card.py <param_card.dat> <g_wzg> <g_x> <MY0> <MX> [WY0]")
        sys.exit(2)
    path = sys.argv[1]
    apply_point(
        path,
        g_wzg=float(sys.argv[2]),
        g_x=float(sys.argv[3]),
        my0=float(sys.argv[4]),
        mx=float(sys.argv[5]),
        wy0=float(sys.argv[6]) if len(sys.argv) > 6 else None,
    )
    print(f"updated {path}")
