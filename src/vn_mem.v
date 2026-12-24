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
  // Every input of the macro gets a strong inverter of its own, and the logic in front absorbs the
  // inversion.  The macro wants edges faster than 0.48 ns on pins that are spread over 417 um;
  // left to itself, the flow drives some of them with a minimum-size gate from a millimetre away.
  // (Not buffers: timing-driven placement begins by deleting every buffer it finds.)
  wire [47:0] in = {en, we, ~we, addr, bm, din};
  wire [47:0] in_d;
  vn_drv u_drv [47:0] (.a(in), .x(in_d));
  wire        en_d, we_d, re_d;
  wire [8:0]  addr_d;
  wire [3:0]  bm_d;
  wire [31:0] din_d;
  assign {en_d, we_d, re_d, addr_d, bm_d, din_d} = in_d;

  RM_IHPSG13_1P_512x32_c2_bm_bist u_sram (
      .A_CLK(clk), .A_MEN(en_d), .A_WEN(we_d), .A_REN(re_d), .A_ADDR(addr_d), .A_DIN(din_d),
      .A_DLY(1'b1), .A_DOUT(dout),
      .A_BM({{8{bm_d[3]}}, {8{bm_d[2]}}, {8{bm_d[1]}}, {8{bm_d[0]}}}),
      .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
      .A_BIST_ADDR(9'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0));
`endif
endmodule

// One driver: x = a.
module vn_drv (input wire a, output wire x);
`ifdef SIM_RTL
  assign x = a;
`else
  (* keep *) sg13cmos5l_inv_4 u_inv (.A(~a), .Y(x));
`endif
endmodule
