// SPDX-License-Identifier: Apache-2.0
// Input line, for any sequence of pictures and any calibration.  The delay cells are left open, so
// every picture of the wire can occur, also ones that no wire produces.
//   (a) `in` gets the sample that is nearest to the instant asked for
//   (b) a stamp is the distance to the edge in 1/64 cycles, rounded down: the division is exact
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* assume (rst_n == !f_init);
  always @(posedge clk) if (!f_init) assume ($stable(n_rise) && $stable(n_fall) && now == $past(now) + 18'd1);
  reg [2:0] age = 3'd0;
  always @(posedge clk) if (rst_n && age != 3'd7) age <= age + 3'd1;

  // the line starts at the pin, right way up, and s2 is the picture of two clocks ago
  reg [71:0] t1, t2;
  always @(posedge clk) begin t1 <= t; t2 <= t1; end
  always @* a_pin: assert (t[0] == a);
  always @(posedge clk) begin
    if (age >= 3'd1) a_s1: assert (s1 == t1);
    if (age >= 3'd2) a_s2: assert (s2 == t2);
  end

  // (a) `at` is in 1/256 taps, counted back from the newest sample
  wire [15:0] at = (szero ? 16'd64 : 16'd64 - {10'd0, sfrac}) * {7'd0, n_rise};
  always @(posedge clk) if (age >= 3'd2) begin
    a_near:   assert ({sidx_q, 8'd0} <= {1'b0, $past(at)} + 17'd128 && ({1'b0, $past(at)} < {sidx_q, 8'd0} + 17'd128 || sidx_q == 7'd71));
    a_sample: assert (sidx_q <= 7'd71 && sbit == s2[sidx_q]);
  end

  // (b) pic: a picture that was in s2 four cycles ago, prior: the one that preceded it
  reg [71:0] pic1, pic2, pic3, pic, prior;
  always @(posedge clk) begin pic1 <= s2; pic2 <= pic1; pic3 <= pic2; pic <= pic3; prior <= pic; end
  reg [6:0] k1, k2, k3, back;                    // taps from the newest sample back to the edge
  always @(posedge clk) begin k1 <= cnt_q; k2 <= k1; back <= k2; end
  (* anyconst *) wire [6:0] probe;
  wire        up    = pic[0];
  wire [15:0] dist  = {1'b0, back, 8'd0} - 16'd128;                                     // half a tap less, in 1/256 taps
  wire [8:0]  taps  = up ? n_rise : n_fall;                                             // per cycle, in 1/4 taps
  wire [23:0] now_p = {now - 18'd4, 6'd0};                                              // when `pic` was in s2
  wire [23:0] ago   = now_p - ev_t;
  always @(posedge clk) if (age >= 3'd6) begin
    a_event: assert (ev == (pic[0] != prior[0]));
    a_where: assert (back >= 7'd1 && back <= 7'd72 && (back == 7'd72 || pic[back] != pic[0]) && (probe >= back || pic[probe] == pic[0]));
    if (ev) begin
      a_pol:   assert (ev_pol == up);
      a_stamp: assert (ago <= 24'd64 && ago * taps <= dist && (dist < (ago + 24'd1) * taps || ago == 24'd64));
    end
  end
  // the raw positions, for the calibration: of the last edge, and of the same edge one picture later
  always @(posedge clk) if (age >= 3'd3) begin
    if (pic1[0] != pic2[0]) a_cal_a: assert ($past(cnt_q) == cal_a || !$past(edge_q));
    a_raw:  assert (cal_a == ($past(edge_q) ? $past(cnt_q) : $past(cal_a)) && cal_b == ($past(edge_qq) ? $past(cnt_q) : $past(cal_b)));
    a_rawp: assert (cal_pol == ($past(edge_q) ? $past(lvl_q) : $past(cal_pol)));
    a_edge: assert (edge_q == (pic1[0] != pic2[0]) && edge_qq == (pic2[0] != pic3[0]) && lvl_q == pic1[0]);
    a_snap: assert (snap == s2[63:0] && $past(s1) == s2);
  end
  always @(posedge clk) if (age >= 3'd6) begin
    c_far:  cover (ev && back == 7'd70 && ago == 24'd63);
    c_near: cover (ev && back == 7'd1 && ago == 24'd0);
    c_clip: cover (ev && back < 7'd72 && ago == 24'd64);
  end
