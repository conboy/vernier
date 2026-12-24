// SPDX-License-Identifier: Apache-2.0
// Output line control, for any request at any time.  The delay cells are left open (their outputs
// can be anything), so what comes out of the line shows which tap the selector really took.
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* assume (rst_n == !f_init);
  always @(posedge clk) if (!f_init) assume ($stable(n_rise) && $stable(n_fall) && $stable(trim_r) && $stable(trim_f));
  reg pv = 1'b0;
  always @(posedge clk) pv <= rst_n;
  wire [15:0] want_q = frac * (lvl ? n_rise : n_fall) + {(lvl ? trim_r : trim_f), 6'd0} + 16'd128;   // 1/256 taps
  wire [5:0]  want = (want_q >= 16'd16384) ? 6'd63 : want_q[13:8];                                   // the line ends at 63
  always @(posedge clk) if (rst_n && pv && $past(pv)) begin
    // the select only moves together with a launch
    if (tap != $past(tap)) a_select: assert (launch != $past(launch));
    // a request is launched in the next cycle, unless that one has to be the line's cycle of rest
    a_launch: assert (launch == (($past(launch) != $past(launch, 2)) ? $past(launch) : $past(lvl)));
    // at the tap nearest to the fraction
    if (launch != $past(launch)) a_tap: assert (tap == $past(want));
  end
  // four taps of guard, then the 64 to choose from; the coarse path goes around the line
  always @* begin
    a_first: assert (t[0] == launch);
    a_out:   assert (y == (fine ? t[{1'b0, tap} + 7'd4] : launch));
  end
  always @(posedge clk) if (rst_n && pv) begin
    c_pulse: cover (launch != $past(launch) && $past(launch, 2) != $past(launch, 3) && tap == 6'd63);   // as fast as it goes
  end
