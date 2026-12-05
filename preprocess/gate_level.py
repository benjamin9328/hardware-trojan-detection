"""Rewrite a Yosys-mapped netlist into the contest netlist style.

Maps library cells (AND2, OR2, ..., dff) to Verilog primitives, turns `assign`
statements into `buf` gates, sanitizes escaped names, and writes DFFs with the
named pins used by the contest netlists: .RN, .SN, .CK, .D, .Q.

Usage: python3 gate_level.py <yosys_output.v> <output.v> <prefix>
"""
import re
import sys

gate_map = {
    'AND2': 'and',
    'OR2': 'or',
    'NAND2': 'nand',
    'NOR2': 'nor',
    'XOR2': 'xor',
    'XNOR2': 'xnor',
    'NOT': 'not',
    'BUF': 'buf',
    'dff': 'dff'
}

def sanitize_name(name):
    """Turn escaped identifiers (e.g. \\key[0] from Yosys) into plain names
    (key_0_). Normal bit-selects of bus signals (e.g. q[0]) are kept as they are,
    matching the bus style of the contest netlists."""
    name = name.strip()
    if not name.startswith('\\'):
        return name
    return name.replace('\\', '').replace('.', '_').replace('[', '_').replace(']', '_')

def process_decl_line(line):
    tokens = re.split(r'([,;\s]+)', line)
    return ''.join([sanitize_name(tok) if re.match(r'\\?\w+(\[\d+\])?', tok) else tok for tok in tokens])

def convert_verilog_to_competition_style(input_path, output_path, prefix):
    with open(input_path, 'r') as f:
        lines = f.readlines()

    output_lines = []
    buffer = ""
    inside_gate = False
    buf_counter = 1
    inside_module = False
    module_lines = []

    for line in lines:
        line = line.strip()

        # Module declaration (may span multiple lines)
        if line.startswith('module ') or inside_module:
            module_lines.append(line)
            if line.endswith(';'):
                inside_module = False
                module_full = ' '.join(module_lines)
                m = re.match(r'module\s+(\w+)\s*\((.*)\)\s*;', module_full)
                if m:
                    modname, portlist = m.groups()
                    tokens = re.split(r'([(),;\s]+)', portlist)
                    sanitized_ports = [sanitize_name(t) if re.match(r'\\?\w+(\[\d+\])?', t) else t for t in tokens]
                    output_lines.append(f'module {modname}(' + ''.join(sanitized_ports) + ');')
                else:
                    output_lines.append(module_full)
                module_lines = []
            else:
                inside_module = True
            continue

        # input / output / wire declarations
        if line.startswith(('input', 'output', 'wire')):
            output_lines.append(process_decl_line(line))
            continue

        # assign -> buf
        if line.startswith('assign'):
            m = re.match(r'assign\s+(\\?\S+)\s*=\s*(\\?\S+)\s*;', line)
            if m:
                dst, src = m.groups()
                dst_s = sanitize_name(dst)
                src_s = sanitize_name(src)
                output_lines.append(f'buf {prefix}buf_{buf_counter} ({dst_s}, {src_s});')
                buf_counter += 1
            else:
                output_lines.append(line)
            continue

        # Gate instance (may span multiple lines)
        if re.match(r'^(AND2|OR2|NAND2|NOR2|XOR2|XNOR2|NOT|BUF|dff)\s+\\?\S+\s*\(', line):
            buffer = line
            if not line.endswith(');'):   # instance continues on the next lines
                inside_gate = True
                continue
        elif inside_gate:
            buffer += ' ' + line
            if line.endswith(');'):
                line = buffer
                inside_gate = False
            else:
                continue
        else:
            output_lines.append(line)
            continue

        # Convert the gate
        m = re.match(r'(\w+)\s+(\\?\S+?)\s*\(\s*(.*?)\s*\);', buffer)
        if m:
            orig_gate, inst_name, ports = m.groups()
            inst_name = sanitize_name(inst_name)
            if orig_gate not in gate_map:
                output_lines.append(buffer)
                continue

            new_gate = gate_map[orig_gate]
            pin_dict = {}
            # Pins as written by Yosys (.A(x)), Genus (.A (x)) or DC (.A(x) )
            for pin_match in re.finditer(r'\.(\w+)\s*\(\s*([^)]+?)\s*\)', ports):
                pin_dict[pin_match.group(1)] = sanitize_name(pin_match.group(2))

            if new_gate == 'dff':
                if all(k in pin_dict for k in ['CLK', 'D', 'Q', 'RST_N']):
                    clk = pin_dict['CLK']
                    d = pin_dict['D']
                    q = pin_dict['Q']
                    rst = pin_dict['RST_N']
                    output_lines.append(f"dff {inst_name}(.RN({rst}), .SN(1'b1), .CK({clk}), .D({d}), .Q({q}));")
                    continue
            elif new_gate in {'and', 'or', 'nand', 'nor', 'xor', 'xnor'}:
                if 'Y' in pin_dict and 'A' in pin_dict and 'B' in pin_dict:
                    y = pin_dict['Y']
                    a = pin_dict['A']
                    b = pin_dict['B']
                    output_lines.append(f'{new_gate} {inst_name} ({y}, {a}, {b});')
                    continue
            elif new_gate in {'not', 'buf'}:
                if 'Y' in pin_dict and 'A' in pin_dict:
                    y = pin_dict['Y']
                    a = pin_dict['A']
                    output_lines.append(f'{new_gate} {inst_name} ({y}, {a});')
                    continue

        output_lines.append(buffer)

    with open(output_path, 'w') as f:
        for out_line in output_lines:
            f.write(out_line + '\n')

    print(f"[INFO] Converted file written to {output_path}")

    # Generic cells left by the synthesis tool mean the design was not mapped
    # onto the contest cell library (e.g., the library failed to load).
    unmapped = [l for l in output_lines if re.search(r'GTECH_|SEQGEN|\$_', l)]
    if unmapped:
        print(f"[ERROR] {len(unmapped)} unmapped generic cells remain, e.g.: {unmapped[0][:80]}")
        print("[ERROR] Check that the synthesis tool loaded the cell library.")
        sys.exit(1)

def main():
    if len(sys.argv) != 4:
        print("Usage: python3 gate_level.py <input.v> <output.v> <prefix>")
        return

    input_file = sys.argv[1]
    output_file = sys.argv[2]
    prefix = sys.argv[3]
    convert_verilog_to_competition_style(input_file, output_file, prefix)

if __name__ == "__main__":
    main()
