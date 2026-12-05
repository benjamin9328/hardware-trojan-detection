# Synthesize an RTL design into a contest-style gate-level netlist with Cadence Genus.
#
# Usage (inside preprocess/genus/):
#   env RTL="../../rtl/top_trojan.v ../../rtl/aes.v" TOP=top OUT=top_genus.v \
#     genus -batch -files syn_genus.tcl
#   python3 ../gate_level.py top_genus.v top_gate.v <prefix>
#
# Flip-flops in the RTL should be written as always blocks (posedge clk, negedge
# rst_n), so that they map onto the dff cell of contest_cells.lib.

set rtl_files [split [string trim $env(RTL)]]
set top       $env(TOP)
set out_file  $env(OUT)

set_db information_level 1
read_libs ../contest_cells.lib

read_hdl -sv $rtl_files
elaborate $top
set_db auto_ungroup both

syn_generic
syn_map
ungroup -flatten -all -force

write_hdl > $out_file
puts "Wrote $out_file"
exit
