// Contest entry point (ICCAD 2025 Problem A, team cada1031).
// Usage: ./cada1031_final -netlist <path/name.v> -output <path/name.txt>
//
// Runs the two-stage pipeline:
//   1) src/netlist_to_graph.py : netlist -> graph (.pt)
//   2) src/detect.py           : graph   -> contest result file
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <string>
#include <unistd.h>

namespace fs = std::filesystem;

int main(int argc, char* argv[]) {
    std::string netlist_path, output_path;
    for (int i = 1; i < argc - 1; ++i) {
        std::string arg = argv[i];
        if (arg == "-netlist") netlist_path = argv[++i];
        else if (arg == "-output") output_path = argv[++i];
    }
    if (netlist_path.empty() || output_path.empty()) {
        std::cerr << "Usage: ./cada1031_final -netlist <path/name.v> -output <path/name.txt>\n";
        return 1;
    }

    // Scripts are located relative to the executable (repository root).
    fs::path root = fs::canonical("/proc/self/exe").parent_path();
    fs::path to_graph = root / "src" / "netlist_to_graph.py";
    fs::path detect = root / "src" / "detect.py";
    fs::path pt_file = fs::temp_directory_path() / ("cada1031_" + std::to_string(getpid()) + ".pt");

    std::string cmd1 = "python3 \"" + to_graph.string() + "\" \"" + netlist_path + "\" \"" + pt_file.string() + "\"";
    std::string cmd2 = "python3 \"" + detect.string() + "\" \"" + pt_file.string() + "\" \"" + output_path + "\"";

    if (std::system(cmd1.c_str()) != 0) {
        std::cerr << "Error: netlist_to_graph.py failed.\n";
        return 1;
    }
    int ret = std::system(cmd2.c_str());
    fs::remove(pt_file);
    if (ret != 0) {
        std::cerr << "Error: detect.py failed.\n";
        return 1;
    }
    return 0;
}
