"""Train the bidirectional GCN on labeled netlists.

Each training netlist designX.v is paired with a reference answer resultX.txt in
the contest output format. A netlist without a result file is treated as
Trojan-free (all gates clean).

Usage:
    python train.py --netlists data/netlists --results data/results \
                    --output ../models/model.pth [--loss focal|ce] [--epochs 1000]
"""
import argparse
import os
import re

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.loader import DataLoader

from model import TrojanDetectionNet
from netlist_to_graph import transform_verilog_to_graph


class FocalLoss(nn.Module):
    """Focal loss: down-weights easy (mostly clean) gates to handle class imbalance."""

    def __init__(self, alpha=0.8, gamma=2.0):
        super().__init__()
        self.alpha, self.gamma = alpha, gamma

    def forward(self, logits, targets):
        ce = F.cross_entropy(logits, targets, reduction="none")
        pt = torch.exp(-ce)
        return (self.alpha * (1 - pt) ** self.gamma * ce).mean()


def result_path_for(netlist_name, results_dir):
    """designX.v -> resultX.txt"""
    m = re.search(r"(\d+)$", os.path.splitext(netlist_name)[0])
    if not m or not results_dir:
        return None
    path = os.path.join(results_dir, f"result{m.group(1)}.txt")
    return path if os.path.exists(path) else None


def load_dataset(netlist_dir, results_dir):
    dataset = []
    for name in sorted(os.listdir(netlist_dir)):
        if not name.endswith(".v"):
            continue
        result = result_path_for(name, results_dir)
        try:
            data = transform_verilog_to_graph(os.path.join(netlist_dir, name), result)
        except Exception as e:
            print(f"[skip] {name}: {e}")
            continue
        if data.x.size(0) > 0:
            dataset.append(data)
            print(f"[ok] {name}: {data.x.size(0)} gates, {int(data.y.sum())} Trojan"
                  f"{'' if result else ' (no result file: Trojan-free)'}")
    return dataset


def evaluate(model, loader, threshold):
    model.eval()
    tp = fp = fn = 0
    with torch.no_grad():
        for data in loader:
            out = model(data.x, data.edge_index_fw, data.edge_index_bw)
            pred = (F.softmax(out, dim=1)[:, 1] > threshold).long()
            tp += int(((pred == 1) & (data.y == 1)).sum())
            fp += int(((pred == 1) & (data.y == 0)).sum())
            fn += int(((pred == 0) & (data.y == 1)).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def main():
    parser = argparse.ArgumentParser(description="Train the BiGCN Trojan detector")
    parser.add_argument("--netlists", required=True, help="directory of training netlists (.v)")
    parser.add_argument("--results", help="directory of reference answers (resultX.txt)")
    parser.add_argument("--output", default="model.pth")
    parser.add_argument("--loss", choices=["focal", "ce"], default="focal",
                        help="focal loss, or cross-entropy with class weights [1, 10]")
    parser.add_argument("--epochs", type=int, default=1000)
    parser.add_argument("--lr", type=float, default=5e-4)
    parser.add_argument("--threshold", type=float, default=0.5, help="threshold for training-time metrics")
    args = parser.parse_args()

    dataset = load_dataset(args.netlists, args.results)
    if not dataset:
        raise SystemExit("No training graphs were loaded.")
    loader = DataLoader(dataset, batch_size=1, shuffle=True)

    model = TrojanDetectionNet()
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)
    if args.loss == "focal":
        criterion = FocalLoss(alpha=0.8, gamma=2.0)
    else:
        class_weights = torch.tensor([1.0, 10.0])
        criterion = lambda out, y: F.cross_entropy(out, y, weight=class_weights)

    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss = 0.0
        for data in loader:
            out = model(data.x, data.edge_index_fw, data.edge_index_bw)
            loss = criterion(out, data.y)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            total_loss += loss.item()
        if epoch % 10 == 0 or epoch == 1:
            p, r, f1 = evaluate(model, loader, args.threshold)
            print(f"Epoch {epoch:04d} | loss {total_loss:.4f} | P {p:.4f} R {r:.4f} F1 {f1:.4f}")

    torch.save(model.state_dict(), args.output)
    print(f"Saved model to {args.output}")


if __name__ == "__main__":
    main()
