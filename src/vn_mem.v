// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// 512x32 single-port SRAM (IHP RM_IHPSG13_1P_512x32_c2_bm_bist), write mask per byte.
module vn_mem (
    input  wire        clk,
    input  wire        en,
    input  wire        we,
    input  wire [8:0]  addr,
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
  // One strong buffer in front of every macro input and one behind every output.  The macro's pins want
  // edges faster than 0.48 ns and a load below 64 fF; they sit on one side of a 417 um wide block, and the
  // router sometimes takes a net to them the long way round, after the last repair step has run.
  wire        en_b, we_b, re_b;
  wire [8:0]  a_b;
  wire [3:0]  bm_b;
  wire [31:0] d_b, q_b;
  vn_drv #(48) u_in  (.a({en, we, ~we, addr, bm, din}), .x({en_b, we_b, re_b, a_b, bm_b, d_b}));
  vn_drv #(32) u_out (.a(q_b), .x(dout));

  RM_IHPSG13_1P_512x32_c2_bm_bist u_sram (
      .A_CLK(clk), .A_MEN(en_b), .A_WEN(we_b), .A_REN(re_b), .A_ADDR(a_b), .A_DIN(d_b),
      .A_DLY(1'b1), .A_DOUT(q_b),
      .A_BM({{8{bm_b[3]}}, {8{bm_b[2]}}, {8{bm_b[1]}}, {8{bm_b[0]}}}),
      .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
      .A_BIST_ADDR(9'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0));
`endif
endmodule

// W strong buffers (plain wires in simulation).
module vn_drv #(parameter W = 1) (input wire [W-1:0] a, output wire [W-1:0] x);
`ifdef SIM_RTL
  assign x = a;
`elsif FORMAL
  assign x = a;
`else
  genvar i;
  generate for (i = 0; i < W; i = i + 1) begin : b
    (* keep *) sg13cmos5l_buf_4 u_drv (.A(a[i]), .X(x[i]));
  end endgenerate
`endif
endmodule
