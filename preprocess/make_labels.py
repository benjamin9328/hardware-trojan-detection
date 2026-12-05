"""Write a reference answer (contest output format) for a synthesized netlist.

Gates whose instance names start with the Trojan prefix (given to Yosys with
-renameprefix when the Trojan module was synthesized) are listed as Trojan gates.
If no gate matches, the netlist is labeled NO_TROJAN.

Usage: python3 make_labels.py <netlist.v> <result.txt> <trojan_prefix>
"""
import re
import sys

GATES = ("and", "or", "nand", "nor", "xor", "xnor", "not", "buf", "dff")


def trojan_gates(netlist_path, prefix):
    names = []
    with open(netlist_path) as f:
        for line in f:
            m = re.match(r"\s*(\w+)\s+([^\s(]+)\s*\(", line)
            if m and m.group(1).lower() in GATES and m.group(2).startswith(prefix):
                names.append(m.group(2))
    return names


def main():
    if len(sys.argv) != 4:
        raise SystemExit("Usage: python3 make_labels.py <netlist.v> <result.txt> <trojan_prefix>")
    netlist, output, prefix = sys.argv[1:]
    names = trojan_gates(netlist, prefix)
    with open(output, "w") as f:
        if not names:
            f.write("NO_TROJAN\n")
        else:
            f.write("TROJANED\nTROJAN_GATES\n")
            f.writelines(n + "\n" for n in names)
            f.write("END_TROJAN_GATES\n")
    print(f"{len(names)} Trojan gates written to {output}")


if __name__ == "__main__":
    main()
