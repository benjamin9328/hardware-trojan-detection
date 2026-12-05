"""Convert a flattened gate-level Verilog netlist into a PyTorch Geometric graph.

Each gate (including DFFs) becomes a node with 18 features; each signal from its
driver gate to a fanout gate becomes a directed edge. Forward and reversed edge
sets are stored separately for the bidirectional GCN.

Usage:
    python netlist_to_graph.py <input.v> <output.pt> [--labels <result.txt>]

--labels takes a reference answer in the contest output format and marks the
listed gates as Trojan (label 1); every other gate is labeled clean (0).
"""
import os
import re
import sys
import torch
from torch_geometric.data import Data
from collections import defaultdict
import networkx

# Define the feature set for gate types, pin roles, and structural properties
NODE_FEATURES = [
    'out_degree', 'has_loops', 'small_cluster', 'dff_constant', 'gate_constant',
    'AND', 'OR', 'NAND', 'NOR', 'NOT', 'BUF', 'XOR', 'XNOR', 'DFF',
    'RN', 'SN', 'CK', 'D'
]

def create_pytorch_data(node_attributes, edge_list, node_labels, trojan_gates=frozenset()):
    """Create PyTorch Geometric Data object."""
    edge_tensor = torch.tensor(edge_list, dtype=torch.long).t().contiguous() if edge_list else torch.empty((2, 0), dtype=torch.long)
    reverse_tensor = edge_tensor[[1, 0], :]

    node_tensor = torch.tensor(node_attributes, dtype=torch.float)
    label_tensor = torch.tensor(
        [1 if name in trojan_gates else 0 for name in node_labels[:len(node_attributes)]],
        dtype=torch.long)

    return Data(
        x=node_tensor,
        edge_index_fw=edge_tensor,
        edge_index_bw=reverse_tensor,
        y=label_tensor,
        gate_names=node_labels
    )

def build_graph(node_categories, signal_origin, signal_destinations):
    """Construct a directed graph using networkx."""
    edge_list = []
    graph_obj = networkx.DiGraph()
    for node_id in node_categories:
        graph_obj.add_node(node_id, type=node_categories[node_id])
    for signal, source_node in signal_origin.items():
        for target_node in signal_destinations[signal]:
            edge_list.append((source_node, target_node))
            graph_obj.add_edge(source_node, target_node)
    return graph_obj, edge_list

def compute_node_features(node_labels, node_categories, pin_assignments, signal_destinations, signal_roles, node_index_map, gate_definitions, graph_obj, signal_origin):
    """Compute node features for the graph."""
    node_attributes = []
    max_outgoing = max(len(signal_destinations[s]) for s in signal_destinations) or 1

    for node_id, name in enumerate(node_labels):
        gate_type = node_categories[node_id]
        pin_map = pin_assignments.get(node_id, {})
        output_sig = pin_map.get('Q') if gate_type == 'DFF' else gate_definitions[node_id].split()[2]
        input_sigs = [val for key, val in pin_map.items() if key in ('D', 'CK', 'RN', 'SN') and val is not None] if gate_type == 'DFF' else \
                     [s.strip() for s in gate_definitions[node_id].split('(')[1].split(')')[0].split(',') if s.strip() and s not in ('', '.', 'Q', 'D', 'CK', 'RN', 'SN')]

        if not output_sig:
            continue

        feature_vec = [0] * len(NODE_FEATURES)

        # Encode gate type
        if gate_type in NODE_FEATURES[5:14]:
            feature_vec[NODE_FEATURES.index(gate_type)] = 1

        # Encode pin roles
        if output_sig in signal_roles:
            for pin_role in signal_roles[output_sig]:
                if pin_role in NODE_FEATURES[14:18]:
                    feature_vec[NODE_FEATURES.index(pin_role)] = 1

        # Compute outgoing connections ratio
        feature_vec[NODE_FEATURES.index('out_degree')] = len(signal_destinations.get(output_sig, [])) / max_outgoing

        # Detect feedback loops
        has_loops = 0
        try:
            for sig in input_sigs:
                if sig in node_index_map:
                    target_id = node_index_map[sig]
                    paths = list(networkx.all_simple_paths(graph_obj.reverse(), node_id, target_id, cutoff=5))
                    if len(paths) > 1:
                        has_loops = 1
                        break
        except networkx.NetworkXNoPath:
            pass
        feature_vec[NODE_FEATURES.index('has_loops')] = has_loops

        # Identify small clusters
        local_graph = networkx.ego_graph(graph_obj, node_id, radius=2)
        feature_vec[NODE_FEATURES.index('small_cluster')] = 1 if len(local_graph) < 5 else 0

        # Check for constant inputs in DFFs
        if gate_type == 'DFF':
            linked = any(val is None or val not in signal_origin for val in pin_map.values() if val is not None)
            feature_vec[NODE_FEATURES.index('dff_constant')] = 1 if linked else 0
        # Check for constant inputs in other gates
        else:
            linked = any(sig in ('1\'b0', '1\'b1') for sig in input_sigs)
            feature_vec[NODE_FEATURES.index('gate_constant')] = 1 if linked else 0

        node_attributes.append(feature_vec)

    return node_attributes

def process_gate_definitions(gate_definitions, verilog_file):
    """Process gate definitions to extract node and signal information."""
    node_index_map = {}
    node_labels = []
    node_categories = {}
    pin_assignments = {}
    signal_origin = {}
    signal_destinations = defaultdict(list)
    signal_roles = defaultdict(set)
    unique_id = 0

    for line in gate_definitions:
        tokens = re.split(r'\s+|(\(|\)|,|;)', line)
        tokens = [t for t in tokens if t and t not in ('(', ')', ',', ';')]
        if len(tokens) < 2:
            print(f"Notice: Ignoring malformed line in {verilog_file}: {line}")
            continue

        gate_type = tokens[0].upper()
        gate_name = tokens[1]
        pin_mapping = {}

        if gate_type == 'DFF':
            try:
                pos = 2
                while pos < len(tokens):
                    if tokens[pos].startswith('.'):
                        pin_name = tokens[pos].lstrip('.')
                        pos += 1
                        if pos >= len(tokens):
                            print(f"Notice: Incomplete DFF pin in {verilog_file}: {line}")
                            break
                        signal_value = tokens[pos]
                        pin_mapping[pin_name] = None if signal_value in ('1\'b0', '1\'b1') else signal_value
                        if signal_value not in ('1\'b0', '1\'b1'):
                            signal_roles[signal_value].add(pin_name)
                        pos += 1
                    else:
                        pos += 1
                output_signal = pin_mapping.get('Q')
                input_signals = [val for key, val in pin_mapping.items() if key in ('D', 'CK', 'RN', 'SN') and val is not None]
            except Exception as error_msg:
                print(f"Notice: Error parsing DFF in {verilog_file}: {line}, reason: {error_msg}")
                continue
        else:
            try:
                output_signal = tokens[2]
                input_signals = tokens[3:] if len(tokens) > 3 else []
            except IndexError:
                print(f"Notice: Invalid gate syntax in {verilog_file}: {line}")
                continue

        if not output_signal:
            print(f"Notice: Skipping gate without output in {verilog_file}: {line}")
            continue

        current_id = unique_id
        node_index_map[gate_name] = current_id
        node_labels.append(gate_name)
        node_categories[current_id] = gate_type
        pin_assignments[current_id] = pin_mapping if gate_type == 'DFF' else {}
        unique_id += 1

        signal_origin[output_signal] = current_id
        for signal in input_signals:
            signal_destinations[signal].append(current_id)

    return node_index_map, node_labels, node_categories, pin_assignments, signal_origin, signal_destinations, signal_roles

def parse_result_file(result_file: str):
    """Read resultX.txt file to extract trojan gate labels."""
    trojan_gates = set()
    if result_file and os.path.exists(result_file):
        try:
            with open(result_file, 'r') as rf:
                lines = rf.readlines()
                if lines and lines[0].strip() == 'TROJANED':
                    start = lines.index('TROJAN_GATES\n') + 1
                    end = lines.index('END_TROJAN_GATES\n')
                    trojan_gates = {line.strip() for line in lines[start:end] if line.strip()}
        except Exception as e:
            print(f"Warning: Failed to parse result file {result_file}: {e}")
    return trojan_gates

def parse_verilog_file(verilog_file: str):
    """Read and parse Verilog file to extract components."""
    try:
        with open(verilog_file, 'r') as input_file:
            content_lines = input_file.readlines()
    except IOError as error:
        raise ValueError(f"Unable to access {verilog_file}: {str(error)}")

    input_ports = set()
    output_ports = set()
    wire_signals = set()
    gate_definitions = []

    for line in content_lines:
        line = line.strip()
        if not line or line.startswith('//'):
            continue
        if line.startswith('input'):
            input_ports.update(re.findall(r'\w+\[*\d*:*\d*\]*', line)[1:])
        elif line.startswith('output'):
            output_ports.update(re.findall(r'\w+\[*\d*:*\d*\]*', line)[1:])
        elif line.startswith('wire'):
            wire_signals.update(re.findall(r'\w+\[*\d*:*\d*\]*', line)[1:])
        elif any(gate_type.lower() in line.split('(')[0].lower() for gate_type in NODE_FEATURES[5:14]):
            gate_definitions.append(line)

    return input_ports, output_ports, wire_signals, gate_definitions

def transform_verilog_to_graph(verilog_file: str, result_file: str = None) -> Data:
    """Convert a Verilog netlist into a PyTorch Geometric Data object."""
    input_ports, output_ports, wire_signals, gate_definitions = parse_verilog_file(verilog_file)
    node_index_map, node_labels, node_categories, pin_assignments, signal_origin, signal_destinations, signal_roles = process_gate_definitions(gate_definitions, verilog_file)
    graph_obj, edge_list = build_graph(node_categories, signal_origin, signal_destinations)
    node_attributes = compute_node_features(node_labels, node_categories, pin_assignments, signal_destinations, signal_roles, node_index_map, gate_definitions, graph_obj, signal_origin)
    trojan_gates = parse_result_file(result_file) if result_file else set()
    return create_pytorch_data(node_attributes, edge_list, node_labels, trojan_gates)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Convert a gate-level netlist to a graph (.pt)")
    parser.add_argument("input_file", help="flattened gate-level Verilog netlist")
    parser.add_argument("output_file", help="output graph file (.pt)")
    parser.add_argument("--labels", help="reference answer (contest format) used as node labels")
    args = parser.parse_args()
    input_file, output_file = args.input_file, args.output_file

    try:
        graph_data = transform_verilog_to_graph(input_file, args.labels)
        torch.save(graph_data, output_file)
        print(f"[DONE] Saved graph data to {output_file}")
    except Exception as e:
        print(f"[FAIL] Error occurred: {e}")
        sys.exit(1)