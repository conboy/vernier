// SPDX-License-Identifier: Apache-2.0
// Output line control, for any request at any time.
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* assume (rst_n == !f_init);
  always @(posedge clk) if (!f_init) assume ($stable(n_rise) && $stable(n_fall));
  reg pv = 1'b0;
  always @(posedge clk) pv <= rst_n;
  reg quiet = 1'b1;                              // no launch in the previous cycle
  always @(posedge clk) quiet <= !rst_n || launch == $past(launch);
  wire [13:0] want = frac * (lvl ? n_rise : n_fall) + 14'd128;
  always @(posedge clk) if (rst_n && pv && $past(pv)) begin
    // the select only moves together with a launch, and launches leave the line a full cycle of rest
    if (tap != $past(tap)) a_select: assert (launch != $past(launch));
    if (launch != $past(launch)) a_rest: assert ($past(launch) == $past(launch, 2));
    // the launched level is the one asked for, at the tap nearest to the fraction
    if (launch != $past(launch)) a_level: assert (launch == $past(lvl) && tap == $past(want[13:8]));
    // a steady request is honoured within two cycles
    if (lvl == $past(lvl) && lvl == $past(lvl, 2)) a_follow: assert (launch == lvl || !$past(busy));
  end

