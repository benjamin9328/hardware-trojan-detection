// Behavioral DFF used by the contest RTL (ICCAD 2025 Problem A, Fig. 2).
// Read by convert_all before synthesis so that designs instantiating `dff`
// can be elaborated; Yosys then maps it onto the dff cell in dff_lib.lib.
// (Reconstructed: the original file was not kept.)
module dff (
    input  wire clk,    // clock
    input  wire rst_n,  // asynchronous active-low reset
    input  wire d,      // data input
    output reg  q       // data output
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            q <= 1'b0;
        else
            q <= d;
    end
endmodule
