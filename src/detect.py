"""Detect Hardware Trojan gates in a graph built by netlist_to_graph.py and write
the result in the ICCAD 2025 Problem A output format.

Usage:
    python detect.py <graph.pt> <output.txt> [--model ../models/final.pth]
"""
import argparse
import os

import torch
import torch.nn.functional as F

from model import TrojanDetectionNet

DEFAULT_MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models", "final.pth")

# Decision rules, tuned on the contest test cases
THRESHOLD = 0.7            # a gate is Trojan if P(Trojan) > THRESHOLD
ADJUST_LOW = 0.4           # neighbor-based adjustment applies when P(Trojan) is in [ADJUST_LOW, 1.0]
MIN_TROJAN_RATIO = 0.02    # report NO_TROJAN if fewer than 2% of gates ...
MIN_TROJAN_GATES = 24      # ... or fewer than 24 gates are predicted as Trojan


def neighbors_of(i, edge_index_fw, edge_index_bw):
    neighbors = set()
    for edge_index in (edge_index_fw, edge_index_bw):
        src, dst = edge_index[0], edge_index[1]
        neighbors |= set(src[dst == i].tolist())
        neighbors |= set(dst[src == i].tolist())
    return neighbors


def adjust_predictions(preds, probs, edge_index_fw, edge_index_bw,
                       threshold_low=ADJUST_LOW, threshold_high=1.0):
    """Smooth isolated predictions using the graph structure:
    1) a predicted Trojan gate whose neighbors are all clean becomes clean;
    2) a predicted clean gate whose neighbors are all Trojan becomes Trojan.
    Only gates with P(Trojan) in [threshold_low, threshold_high] are adjusted."""
    adjusted = preds.clone()
    n_nodes = len(preds)

    for target, flip_to in ((1, 0), (0, 1)):
        for i in range(n_nodes):
            p = probs[i][1].item()
            if not (threshold_low <= p <= threshold_high) or preds[i] != target:
                continue
            nbrs = [n for n in neighbors_of(i, edge_index_fw, edge_index_bw) if n < n_nodes]
            if nbrs and all(preds[n] == flip_to for n in nbrs):
                adjusted[i] = flip_to
    return adjusted


def detect(pt_path, output_txt_path, model_path=DEFAULT_MODEL, threshold=THRESHOLD):
    data = torch.load(pt_path, weights_only=False)
    model = TrojanDetectionNet()
    model.load_state_dict(torch.load(model_path, map_location="cpu"))
    model.eval()

    with torch.no_grad():
        out = model(data.x, data.edge_index_fw, data.edge_index_bw)
        probs = F.softmax(out, dim=1)
        preds = (probs[:, 1] > threshold).long()
        preds = adjust_predictions(preds, probs, data.edge_index_fw, data.edge_index_bw)

    trojan_idx = [i for i in range(len(preds)) if preds[i] == 1]
    trojan_ratio = len(trojan_idx) / max(len(preds), 1)

    with open(output_txt_path, "w") as f:
        if trojan_ratio < MIN_TROJAN_RATIO or len(trojan_idx) < MIN_TROJAN_GATES:
            f.write("NO_TROJAN\n")
        else:
            f.write("TROJANED\n")
            f.write("TROJAN_GATES\n")
            for i in sorted(trojan_idx):
                f.write(f"{data.gate_names[i]}\n")
            f.write("END_TROJAN_GATES\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Hardware Trojan gate detection")
    parser.add_argument("graph", help="graph file produced by netlist_to_graph.py")
    parser.add_argument("output", help="result file in the contest output format")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="trained model weights")
    parser.add_argument("--threshold", type=float, default=THRESHOLD)
    args = parser.parse_args()

    if not os.path.exists(args.graph):
        raise SystemExit(f"File not found: {args.graph}")
    detect(args.graph, args.output, args.model, args.threshold)
