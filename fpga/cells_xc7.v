// SPDX-License-Identifier: Apache-2.0
// The five IHP macros that src/ instantiates by name, for Xilinx 7-series.
// With these the FPGA build uses the files in src/ unchanged.
`default_nettype none

`ifndef SIM_RTL
// Delay tap: one LUT and its routing.  place.py pins every tap to a site.
module sg13cmos5l_dlygate4sd3_1 (input wire A, output wire X);
  (* keep, DONT_TOUCH = "yes" *) LUT1 #(.INIT(2'b10)) u_lut (.I0(A), .O(X));
endmodule

module sg13cmos5l_mux4_1 (input wire A0, input wire A1, input wire A2, input wire A3,
                          input wire S0, input wire S1, output wire X);
  (* keep, DONT_TOUCH = "yes" *) LUT6 #(.INIT(64'hFF00F0F0CCCCAAAA)) u_lut
      (.I0(A0), .I1(A1), .I2(A2), .I3(A3), .I4(S0), .I5(S1), .O(X));
endmodule

module sg13cmos5l_buf_2 (input wire A, output wire X);
  assign X = A;
endmodule

module sg13cmos5l_inv_4 (input wire A, output wire Y);
  assign Y = ~A;
endmodule
`endif

// 512x32 single port, write mask per bit in the macro but per byte in Vernier.
// Like the macro with REN = ~WEN, the output holds its value during a write.
module RM_IHPSG13_1P_512x32_c2_bm_bist (
    input  wire        A_CLK,
    input  wire        A_MEN,
    input  wire        A_WEN,
    input  wire        A_REN,
    input  wire [8:0]  A_ADDR,
    input  wire [31:0] A_DIN,
    input  wire        A_DLY,
    output reg  [31:0] A_DOUT,
    input  wire [31:0] A_BM,
    input  wire        A_BIST_CLK, input wire A_BIST_EN, input wire A_BIST_MEN,
    input  wire        A_BIST_WEN, input wire A_BIST_REN, input wire [8:0] A_BIST_ADDR,
    input  wire [31:0] A_BIST_DIN, input wire [31:0] A_BIST_BM
);
  (* ram_style = "block" *) reg [31:0] mem [0:511];
  integer b;
  always @(posedge A_CLK) begin
    for (b = 0; b < 4; b = b + 1)
      if (A_MEN & A_WEN & A_BM[8*b]) mem[A_ADDR][8*b+:8] <= A_DIN[8*b+:8];
    if (A_MEN & ~A_WEN) A_DOUT <= mem[A_ADDR];
  end
endmodule
