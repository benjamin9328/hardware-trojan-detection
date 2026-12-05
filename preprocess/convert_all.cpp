// Batch-synthesize RTL designs into contest-style gate-level netlists.
// Usage (run inside preprocess/): ./convert_all <verilog_dir> <prefix>
// For each <name>.v, Yosys flattens and maps the design onto 2-input primitives
// and DFFs, then gate_level.py rewrites it as <name>_gate.v.
#include <iostream>
#include <filesystem>
#include <string>
#include <cstdlib>
#include <sstream>
#include <cstdio>

namespace fs = std::filesystem;

int main(int argc, char* argv[]) {
    if (argc != 3) {
        std::cerr << "Usage: ./convert_all <verilog_dir> <prefix>\n";
        return 1;
    }

    std::string dir_path = argv[1];
    std::string user_prefix = argv[2];
    std::string tmp_file = "tmp_yosys_output.v";

    if (!fs::is_directory(dir_path)) {
        std::cerr << "[ERROR] Not a valid directory: " << dir_path << "\n";
        return 1;
    }

    for (const auto& entry : fs::directory_iterator(dir_path)) {
        // Only process .v files at the top level of the directory
        if (entry.is_regular_file() && entry.path().extension() == ".v") {
            std::string input_path = entry.path().string();
            std::string filename = entry.path().stem().string();         // e.g., top_trojan3_aes
            std::string output_path = entry.path().parent_path().string() + "/" + filename + "_gate.v";
            std::string prefix = user_prefix + filename + "_";           // e.g., u_top_trojan3_aes_

            std::ostringstream yosys_cmd;
            yosys_cmd << "yosys -p \""
                      << "read_verilog " << input_path << "; "
                      << "read_verilog primitive_gates.v; "
                      << "hierarchy -check -top " << filename << "; "
                      << "proc -norom; "
                      << "flatten; "
                      << "splitnets -ports; "
                      << "techmap; "
                      << "dfflibmap -liberty dff_lib.lib; "
                      << "abc -liberty primitives.lib; "
                      << "clean; "
                      << "write_verilog -noattr -noexpr -renameprefix " << prefix << " " << tmp_file << "\"";

            std::cout << "[INFO] Processing: " << input_path << "\n";
            int ret1 = system(yosys_cmd.str().c_str());
            if (ret1 != 0) {
                std::cerr << "[ERROR] Yosys failed for " << input_path << "\n";
                continue;
            }

            std::ostringstream py_cmd;
            py_cmd << "python3 gate_level.py " << tmp_file << " " << output_path << " " << prefix;
            int ret2 = system(py_cmd.str().c_str());
            if (ret2 != 0) {
                std::cerr << "[ERROR] gate_level.py failed for " << input_path << "\n";
                continue;
            }

            std::cout << "[INFO] Output saved to " << output_path << "\n";
        }
    }

    return 0;
}
