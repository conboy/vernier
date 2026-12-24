// SPDX-License-Identifier: Apache-2.0
// Tapped delay lines: the only blocks in Vernier whose behaviour depends on
// real gate delay.  Everything here is hand-instantiated so that synthesis
// and the resizer leave the taps alone (see src/vernier.sdc, config.json).
`default_nettype none

// One delay tap. ~0.41 ns typical, 0.30 fast, 0.63 slow.
module vn_dly (input wire a, output wire x);
`ifdef SIM_RTL
  `ifndef VN_TAP_R
    `define VN_TAP_R 0.415
    `define VN_TAP_F 0.430
  `endif
  reg q;
  initial q = 1'b1;
  // transport delay, separate rise and fall
  always @(a) if (a) q <= #(`VN_TAP_R) 1'b1; else q <= #(`VN_TAP_F) 1'b0;
  assign x = q;
`elsif FORMAL
  (* anyseq *) wire open;                      // time does not exist here: any output at all
  assign x = open;
  wire _unused = a;
`else
  (* keep *) sg13cmos5l_dlygate4sd3_1 u_dly (.A(a), .X(x));
`endif
endmodule

module vn_mux4 (input wire [3:0] d, input wire [1:0] s, output wire x);
`ifdef SIM_RTL
  assign x = d[s];
`elsif FORMAL
  assign x = d[s];
`else
  (* keep *) sg13cmos5l_mux4_1 u_mux (.A0(d[0]), .A1(d[1]), .A2(d[2]), .A3(d[3]),
                                      .S0(s[0]), .S1(s[1]), .X(x));
`endif
endmodule

// Select buffer.  The selectors are off limits to the resizer, so their
// select pins get a driver here.
module vn_sbuf (input wire a, output wire x);
`ifdef SIM_RTL
  assign x = a;
`elsif FORMAL
  assign x = a;
`else
  (* keep *) sg13cmos5l_buf_2 u_sb (.A(a), .X(x));
`endif
endmodule

// An inverter that stays: the driver of a net that needs sharp edges, or the only load of a weak
// one.  The logic on its other side absorbs the inversion.  (A buffer would not do: timing-driven
// placement begins by deleting every buffer it finds.)
module vn_inv (input wire a, output wire y);
`ifdef SIM_RTL
  assign y = ~a;
`elsif FORMAL
  assign y = ~a;
`else
  (* keep *) sg13cmos5l_inv_4 u_inv (.A(a), .Y(y));
`endif
endmodule

// Balanced 64:1 selector, same number of cells on every path.
module vn_mux64 (input wire [63:0] d, input wire [5:0] s, output wire x);
  wire [15:0] a;
  wire [3:0]  b;
  wire [7:0]  sa;                           // s[1:0], four copies
  wire [3:0]  sb;                           // s[5:2]
  genvar i;
  generate
    for (i = 0; i < 8; i = i + 1) begin : g_sa
      vn_sbuf u (.a(s[i%2]), .x(sa[i]));
    end
    for (i = 0; i < 4; i = i + 1) begin : g_sb
      vn_sbuf u (.a(s[i+2]), .x(sb[i]));
    end
    for (i = 0; i < 16; i = i + 1) begin : g_a
      vn_mux4 m (.d(d[4*i+:4]), .s(sa[2*(i/4)+:2]), .x(a[i]));
    end
    for (i = 0; i < 4; i = i + 1) begin : g_b
      vn_mux4 m (.d(a[4*i+:4]), .s(sb[1:0]), .x(b[i]));
    end
  endgenerate
  vn_mux4 m_c (.d(b), .s(sb[3:2]), .x(x));
endmodule

// Output line: places an edge `frac`/64 of a cycle after a clock edge.
// The requested level arrives in lvl/frac; one cycle later the launch flop
// toggles and the tap select moves with it.  Four guard taps ahead of tap 0
// make sure the select has settled before the edge reaches the selector.
// Launches are at least two cycles apart (an engine cannot ask for more, and
// `busy` enforces it regardless), so the line is quiet when the select moves.
module vn_outline (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       lvl,
    input  wire [5:0] frac,
    input  wire       fine,    // 0: bypass, edge on the clock
    input  wire [8:0] n_rise,  // taps per clock period, unsigned 7.2
    input  wire [8:0] n_fall,
    input  wire [3:0] trim_r,  // extra taps, unsigned 2.2: evens out the pad path,
    input  wire [3:0] trim_f,  // which is not equally fast for both edges
    output wire       y
);
  reg        launch, busy;
  reg  [5:0] tap;
  wire [8:0]  n    = lvl ? n_rise : n_fall;
  wire [3:0]  trim = lvl ? trim_r : trim_f;
  wire [15:0] prod = frac * n + {6'd0, trim, 6'd0} + 16'd128;
  wire [5:0]  pick = (prod[15:14] != 2'b00) ? 6'd63 : prod[13:8];
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      launch <= 1'b1;
      busy   <= 1'b0;
      tap    <= 6'd0;
    end else begin
      busy <= 1'b0;
      if (lvl != launch && !busy) begin
        launch <= lvl;
        busy   <= 1'b1;
        tap    <= pick;
      end
    end
  wire [67:0] t;
  assign t[0] = launch;
  genvar i;
  generate
    for (i = 0; i < 67; i = i + 1) begin : g_t
      vn_dly d (.a(t[i]), .x(t[i+1]));
    end
  endgenerate
  wire m;
  vn_mux64 u_sel (.d(t[67:4]), .s(tap), .x(m));
  assign y = fine ? m : launch;
  wire _unused = &{1'b0, prod[7:0]};
`ifdef VN_PROPS
`include "outline_props.vh"
`endif
endmodule

// Input line: every clock takes a 72-sample picture of the last period of
// the wire.  From it come (a) the level at any 1/64-cycle instant and
// (b) a 1/64-cycle timestamp for each edge.  72 samples are more than one
// clock at the fast corner (tap delays 0.25 ns), so no edge falls between two
// pictures.
module vn_inline (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        a,          // raw, asynchronous
    input  wire [17:0] now,
    input  wire [8:0]  n_rise,     // taps per clock period, unsigned 7.2
    input  wire [8:0]  n_fall,
    input  wire [5:0]  sfrac,      // sample instant inside this cycle ...
    input  wire        szero,      // ... or its start
    output wire        sbit,       // the level there, one cycle later
    output reg         ev,         // an edge was seen
    output reg         ev_pol,     // 1 = rising
    output reg  [23:0] ev_t,       // when, 18.6 cycles
    output reg  [6:0]  cal_a,      // raw tap position of the last edge ...
    output reg  [6:0]  cal_b,      // ... and of the same edge one clock later
    output reg         cal_pol,
    output wire [63:0] snap
);
  localparam NS = 72;
  wire [NS-1:0] t;
  vn_inv u_a (.a(~a), .y(t[0]));
  genvar i;
  generate
    for (i = 0; i < NS - 1; i = i + 1) begin : g_t
      vn_dly d (.a(t[i]), .x(t[i+1]));
    end
  endgenerate

  (* keep *) reg [NS-1:0] s1;      // may go metastable; only s2 is used
  reg [NS-1:0] s2;
  always @(posedge clk) begin
    s1 <= t;
    s2 <= s1;
  end
  assign snap = s2[63:0];

  // (a) the level at `sfrac`: which sample that is, is worked out in the cycle
  // before it is used.  szero comes late, so it only chooses between two results.
  wire [15:0] sprod = {9'd0, 7'd64 - {1'b0, sfrac}} * {7'd0, n_rise} + 16'd128;
  wire [15:0] sprod0 = {1'b0, n_rise, 6'd0} + 16'd128;
  wire [6:0]  sidx  = szero ? sprod0[14:8] : sprod[14:8];
  wire        sbig  = szero ? sprod0[15] : sprod[15];
  reg  [6:0]  sidx_q;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) sidx_q <= 7'd0;
    else sidx_q <= (sbig | sidx > NS - 1) ? 7'd71 : sidx;
  assign sbit = s2[sidx_q];

  // (b) distance, in taps, from the newest sample back to the last edge
  reg [6:0] cnt;
  integer k;
  always @* begin
    cnt = 7'd72;
    for (k = NS - 1; k > 0; k = k - 1)
      if (s2[k] != s2[0]) cnt = k[6:0];
  end
  reg        lvl_q, edge_q, edge_qq;
  reg [6:0]  cnt_q;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      lvl_q <= 1'b1; edge_q <= 1'b0; edge_qq <= 1'b0; cnt_q <= 7'd72;
      cal_a <= 7'd0; cal_b <= 7'd0; cal_pol <= 1'b0;
    end else begin
      lvl_q   <= s2[0];
      edge_q  <= s2[0] != lvl_q;
      edge_qq <= edge_q;
      cnt_q   <= cnt;
      if (edge_q) begin cal_a <= cnt_q; cal_pol <= lvl_q; end
      if (edge_qq) cal_b <= cnt_q;
    end

  // taps -> 1/64 cycles: q = (cnt - 1/2) * 64 / N, by long division over
  // two cycles (quotient bits 6-4, then 3-0)
  wire [8:0]  n = lvl_q ? n_rise : n_fall;
  reg  [15:0] ra, r;
  reg  [6:0]  qa, q;
  integer j;
  always @* begin
    ra = {1'b0, cnt_q, 8'd0} - 16'd128;
    qa = 7'd0;
    for (j = 6; j >= 4; j = j - 1)
      if (ra >= ({7'd0, n} << j)) begin
        ra = ra - ({7'd0, n} << j);
        qa[j] = 1'b1;
      end
  end
  reg [15:0] ra_q;
  reg [6:0]  qa_q;
  reg [8:0]  n_q;
  always @* begin
    r = ra_q;
    q = qa_q;
    for (j = 3; j >= 0; j = j - 1)
      if (r >= ({7'd0, n_q} << j)) begin
        r = r - ({7'd0, n_q} << j);
        q[j] = 1'b1;
      end
    if (q > 7'd64) q = 7'd64;
  end
  reg [6:0] q_q;
  reg       e1, p1, e2, p2;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      ra_q <= 16'd0; qa_q <= 7'd0; n_q <= 9'd0; e1 <= 1'b0; p1 <= 1'b0;
      q_q <= 7'd0; e2 <= 1'b0; p2 <= 1'b0; ev <= 1'b0; ev_pol <= 1'b0; ev_t <= 24'd0;
    end else begin
      ra_q <= ra; qa_q <= qa; n_q <= n; e1 <= edge_q; p1 <= lvl_q;
      q_q <= q; e2 <= e1; p2 <= p1;
      ev  <= e2; ev_pol <= p2;
      // s1 was taken at the start of cycle m; now == m + 4 here.  `in` at time T
      // looks at the wire one cycle before T, so stamps carry the same offset:
      // an edge stamped T is exactly where `in` at T would have looked.
      if (e2) ev_t <= {now - 18'd3, 6'd0} - {17'd0, q_q};
    end
  wire _unused = &{1'b0, sprod[7:0], sprod0[7:0]};
`ifdef VN_PROPS
`include "inline_props.vh"
`endif
endmodule
