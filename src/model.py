"""Bidirectional GCN for gate-level Hardware Trojan detection."""
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.nn import GCNConv


class DualGraphConvLayer(nn.Module):
    """Runs one GCN on forward edges and one on reversed edges, then fuses them."""

    def __init__(self, input_dim, output_dim):
        super().__init__()
        self.forward_conv = GCNConv(input_dim, output_dim)
        self.backward_conv = GCNConv(input_dim, output_dim)
        self.fusion_layer = nn.Linear(2 * output_dim, output_dim)

    def forward(self, features, forward_edges, backward_edges):
        forward_features = self.forward_conv(features, forward_edges)      # fan-in context
        backward_features = self.backward_conv(features, backward_edges)   # fan-out context
        combined = torch.cat([forward_features, backward_features], dim=1)
        return F.relu(self.fusion_layer(combined))


class TrojanDetectionNet(nn.Module):
    """Stacked bidirectional GCN layers; the outputs of all layers are concatenated
    (jumping knowledge) before a linear node classifier (clean / Trojan)."""

    def __init__(self, in_channels=18, hidden_channels=36, out_channels=2, num_layers=3):
        super().__init__()
        self.conv_layers = nn.ModuleList()
        for layer_idx in range(num_layers):
            self.conv_layers.append(
                DualGraphConvLayer(in_channels if layer_idx == 0 else hidden_channels,
                                   hidden_channels))
        self.final_classifier = nn.Linear(hidden_channels * num_layers, out_channels)

    def forward(self, features, forward_edges, backward_edges):
        layer_outputs = []
        x = features
        for layer in self.conv_layers:
            x = layer(x, forward_edges, backward_edges)
            layer_outputs.append(x)
        return self.final_classifier(torch.cat(layer_outputs, dim=1))
