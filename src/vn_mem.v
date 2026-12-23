// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// 1024x32 single-port SRAM (IHP RM_IHPSG13_1P_1024x32_c2_bm_bist), write mask per byte.
module vn_mem (
    input  wire        clk,
    input  wire        en,
    input  wire        we,
    input  wire [9:0]  addr,
    input  wire [3:0]  bm,
    input  wire [31:0] din,
    output wire [31:0] dout
);
`ifdef FORMAL
  // any contents at all: a proof with this model covers every program
  (* anyseq *) wire [31:0] free;
  reg [31:0] q;
  always @(posedge clk) if (en && !we) q <= free;
  assign dout = q;
`else
  RM_IHPSG13_1P_1024x32_c2_bm_bist u_sram (
      .A_CLK(clk), .A_MEN(en), .A_WEN(we), .A_REN(~we), .A_ADDR(addr), .A_DIN(din),
      .A_DLY(1'b1), .A_DOUT(dout),
      .A_BM({{8{bm[3]}}, {8{bm[2]}}, {8{bm[1]}}, {8{bm[0]}}}),
      .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
      .A_BIST_ADDR(10'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0));
`endif
endmodule
