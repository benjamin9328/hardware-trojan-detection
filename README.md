# Hardware Trojan Detection on Gate-Level Netlists

A graph neural network that finds Hardware Trojans in flattened gate-level netlists.
Each netlist is converted into a directed graph of gates, and a **bidirectional GCN**
classifies every gate as clean or Trojan. From the gate predictions, the tool decides
whether the whole design is Trojaned and lists the Trojan gates.

This is my solo entry (team `cada1031`) to **Problem A of the 2025 CAD Contest at ICCAD**,
*Hardware Trojan Detection on Gate-Level Netlist*, sponsored by Cadence Design Systems
(March – September 2025). Problem description and test cases:
[iccad-contest.org/2025/Problems.html](https://www.iccad-contest.org/2025/Problems.html)

## Method

```
gate-level netlist (.v)
   │  netlist_to_graph.py
   ▼
directed gate graph: 18 features per gate, forward + reversed edges
   │  detect.py
   ▼
3-layer bidirectional GCN ──► P(Trojan) for every gate
   │
   ▼
threshold + neighbor-based adjustment ──► TROJANED + gate list / NO_TROJAN
```

**Graph construction.** Every gate and flip-flop is a node; an edge goes from the gate
driving a signal to each gate it feeds. Each node has 18 features:

- gate type, one-hot: AND, OR, NAND, NOR, NOT, BUF, XOR, XNOR, DFF
- DFF pin role of the gate's output: RN, SN, CK, D
- normalized fan-out
- reconvergent paths within 5 levels of the gate's inputs
- small local cluster (fewer than 5 nodes within 2 hops)
- a DFF pin driven directly by an undriven signal (e.g., a primary input), or a logic gate with a constant input (`1'b0` / `1'b1`)

**Model.** Each layer runs one GCN on the forward edges (fan-in context) and one on the
reversed edges (fan-out context), concatenates the two results, and fuses them with a
linear layer. The outputs of all three layers are concatenated before the node
classifier (hidden size 36). Trojan gates are a small minority, so the model is trained
with focal loss.

**Post-processing.**
1. A gate is predicted as Trojan when P(Trojan) > 0.7.
2. Isolated predictions are smoothed: a predicted Trojan gate whose neighbors are all
   clean becomes clean, and a predicted clean gate whose neighbors are all Trojan becomes
   Trojan (only for gates with P(Trojan) ≥ 0.4).
3. If fewer than 24 gates, or fewer than 2% of all gates, are predicted as Trojan, the
   design is reported as `NO_TROJAN`.

The thresholds were tuned on the contest test cases.

**Development.** I started with a 2-layer GCN with weighted cross-entropy, moved to the
bidirectional GCN, and compared focal loss with class-weighted cross-entropy. Expanding
the node features from 16 to 18 and the hidden size from 32 to 36 gave the best accuracy.

## Results (final evaluation, 60 hidden designs)

| Metric | Value |
| --- | --- |
| Trojaned designs detected | **33 / 40** |
| Mean gate-level recall on detected designs | **0.78** (14 designs at 1.0) |
| Correct Trojaned / Trojan-free verdict | 44 / 60 |
| Gate-level F1 on detected designs | mean 0.41, best 0.80 |
| Executed without crash or timeout | 60 / 60 |
| Total score | 101.54 / 160 |

Scoring: a case earns 2 points when the Trojaned / Trojan-free verdict is correct, plus
the F1 score of the reported Trojan gates for Trojaned designs. The main weakness is
precision (false-positive gates and false alarms on Trojan-free designs); see
[Analysis and Future Work](#analysis-and-future-work).

## Analysis and Future Work

**Breakdown of the hidden test set.**

| | Correct | Wrong |
| --- | --- | --- |
| Trojaned designs (40) | 33 detected | 7 missed |
| Trojan-free designs (20) | 11 cleared | 9 false alarms |

On the 33 detected Trojaned designs, the reported Trojan gates reach a mean **recall of
0.78** but a mean **precision of 0.41** (gate-level F1: mean 0.41, best 0.80). In 14
designs the model found every Trojan gate (recall 1.0) but also flagged many clean gates
(precision below 0.25).

**What limits the current approach.**
- *Over-flagging.* Gate-level predictions are made node by node; a Trojan region is
  found, but the boundary around it is too loose, which lowers precision.
- *Fixed design-level rules.* The Trojaned / Trojan-free verdict uses fixed thresholds
  (24 gates or 2% of gates), tuned on the contest test cases. They do not adapt to design size,
  which causes both false alarms and missed Trojans (16 wrong verdicts).
- *Training data.* The training netlists cover only a limited set of host designs and
  Trojan types, so the model generalizes poorly to unseen designs.

**Future work.**
1. **Separate design-level classifier.** Decide Trojaned / Trojan-free with a graph-level
   model (e.g., pooling over node embeddings) instead of counting flagged gates.
2. **Region-level refinement.** Group flagged gates into connected subgraphs and keep
   only regions with a high combined score, to cut false positives and raise precision.
3. **Adaptive thresholds.** Calibrate the gate threshold per design (e.g., from the
   probability distribution of each netlist) instead of a global 0.7.
4. **Richer structural features.** Add controllability / observability (SCOAP) and
   signal-probability features, which are known indicators of rarely activated Trojan
   triggers.
5. **More diverse training data.** Insert Trojans into more host designs and vary
   synthesis settings and cell libraries more widely, so the model does not overfit to one
   synthesis style.

## Training data

The contest provides Trojan RTL definitions and 30 public netlists with reference
answers. To get more labeled training data, I inserted Trojan circuits into host designs
(including AES-128 Trojan benchmarks from [Trust-Hub](https://trust-hub.org/)),
synthesized them into contest-style netlists with Yosys and Cadence Genus, and labeled
the Trojan gates by their instance-name prefix. The datasets themselves are not included
in this repository.

## Repository Structure

```
hardware-trojan-detection/
├── src/
│   ├── netlist_to_graph.py   # netlist -> graph with 18 node features
│   ├── model.py              # bidirectional GCN
│   ├── detect.py             # inference + post-processing, writes the contest output
│   ├── train.py              # training
│   └── cada1031_final.cpp    # contest executable wrapper
├── preprocess/
│   ├── convert_all.cpp       # batch synthesis of RTL with Yosys
│   ├── gate_level.py         # rewrites Yosys output in the contest netlist style
│   ├── make_labels.py        # writes reference answers from Trojan name prefixes
│   ├── primitives.lib        # 2-input primitive gate library for Yosys ABC mapping
│   ├── dff_lib.lib           # DFF cell library for Yosys
│   ├── primitive_gates.v     # behavioral DFF used by the RTL
│   ├── contest_cells.lib     # contest cell library for Genus
│   └── genus/syn_genus.tcl   # Genus synthesis flow
├── models/final.pth          # final trained weights
├── Dockerfile
└── requirements.txt
```

## Usage

### Installation
```bash
git clone https://github.com/benjamin9328/hardware-trojan-detection.git
cd hardware-trojan-detection
pip install -r requirements.txt
```

### Detection
```bash
cd src
python netlist_to_graph.py design.v design.pt
python detect.py design.pt result.txt
```

Or build the contest executable, which runs both steps:
```bash
g++ -std=c++17 -O2 src/cada1031_final.cpp -o cada1031_final
./cada1031_final -netlist design.v -output result.txt
```

With Docker:
```bash
docker build -t trojan-detector .
docker run --rm -v $(pwd)/data:/data trojan-detector -netlist /data/design.v -output /data/result.txt
```

Output format:
```
TROJANED
TROJAN_GATES
g13
g14
...
END_TROJAN_GATES
```
or `NO_TROJAN` for a Trojan-free design.

### Training
Put the training netlists (`designX.v`) and reference answers (`resultX.txt`, contest
output format) in two directories. A netlist without a result file is treated as
Trojan-free.
```bash
cd src
python train.py --netlists ../data/netlists --results ../data/results --output ../models/model.pth
```
Use `--loss ce` for class-weighted cross-entropy instead of focal loss.

### Generating training netlists
RTL designs are synthesized onto the contest cell set (2-input primitive gates and an
asynchronous-reset DFF), then rewritten in the contest netlist style by `gate_level.py`.
Two synthesis flows are provided.

**Yosys** (open source; run inside `preprocess/`):
```bash
g++ -std=c++17 convert_all.cpp -o convert_all
./convert_all <rtl_dir> <prefix>           # <name>.v -> <name>_gate.v
```

**Cadence Genus** (run inside `preprocess/genus/`):
```bash
env RTL="design.v trojan.v" TOP=top OUT=top_genus.v genus -batch -files syn_genus.tcl
python3 ../gate_level.py top_genus.v top_gate.v <prefix>
```

Then write the reference answer from the Trojan instance-name prefix:
```bash
python3 make_labels.py top_gate.v result.txt <trojan_prefix>
```

## Contact

Chi-Lun Chen — chilunchen28@gmail.com
