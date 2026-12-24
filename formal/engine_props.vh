// SPDX-License-Identifier: Apache-2.0
// Engine properties, included into vn_engine when VN_PROPS is defined.
// Every input is free: memory contents (so: every program), host, pins, flags,
// queues.  Only the reset and the free-running clock counter are assumed.
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* assume (rst_n == !f_init);
  always @(posedge clk) if (!f_init) assume (now == $past(now) + 18'd1);
  reg        pv = 1'b0;
  always @(posedge clk) pv <= rst_n;
    reg  [1:0] since = 2'd3;                       // cycles since the last pin action
  always @(posedge clk) since <= !rst_n ? 2'd3 : fire_at ? 2'd0 : (since == 2'd3) ? 2'd3 : since + 2'd1;

  // the increment for the instruction in `ir`, worked out afresh
  wire [21:0] p_ir     = p[dfield[5:4]];
  wire [23:0] delta_ir = (dfield[7:6] == 2'b00) ? {12'd0, dfield[5:0], 6'd0} : (dfield[7:6] == 2'b01) ? {15'd0, dfield[5:0], 3'd0}
                       : (dfield[7:6] == 2'b10) ? {2'd0, p_ir >> dfield[3:1]} : {2'd0, p_ir} + {{14{dfield[3]}}, dfield[3:0], 6'd0};

  always @(posedge clk) if (rst_n && pv) begin
    // 1. nothing but a timed instruction, a start or a stop moves a pin
    if (o_lvl != $past(o_lvl) || o_oe != $past(o_oe) || b_lvl != $past(b_lvl) || b_oe != $past(b_oe))
      a_cause: assert ($past(fire_at) || $past(!run) || $past(halting) || $past(state) == 2'd0);
    // 2. a timed instruction never fires before its deadline ...
    if (fire_at) a_not_early: assert (($signed(now - tn[23:6])) >= 0);
    // 3. ... and fires exactly on it or leaves a mark (strict mode also stops the engine)
    if ($past(fire_at) && $past(now != tn[23:6]) && !$past(c_track) && !$past(clr_sticky) && !$past(regwr))
      a_late_flag: assert (st_late);
    if ($past(fire_at) && $past(now != tn[23:6]) && $past(c_strict))
      a_strict: assert (state == 2'd0 && o_oe == 4'd0 && !b_oe);
    // 4. the fraction that goes to the line belongs to that deadline
    if ($past(fire_at) && $past(now == tn[23:6])) a_frac: assert (o_frac == $past(tn[5:0]));
    // 5. pin actions are at least two cycles apart: what vn_outline relies on
    if (fire_at) a_spacing: assert (since != 2'd0);
    // 6. a stopped or halted engine lets go of every pin
    if ($past(!run) || $past(halting)) a_release: assert (o_oe == 4'd0 && !b_oe);
    // 7. the queues are respected
    if (tx_pop) a_pop: assert (!tx_empty);
    // 8. programs cannot leave their 256 words
    if ($past(mem_en) && state == 2'd1) a_fetch: assert (!$past(mem_addr[8]));
    // 8b. why the early fetch is safe: `far` means the deadline cannot be met
    //     in this cycle, and `ontime` means T's whole part is one behind `now`
    if (far_q && exec && timed) a_far: assert (dn[17] && !fire_at && !tmo);
    if (ontime_q) a_ontime: assert (state == S_FETCH && t[23:6] == now - 18'd1);
    if (exec && !timed) a_done_nt: assert (done == done_nt);
    // 8c. a timed instruction that cannot complete for want of a word leaves the
    //     port alone, unless `feed` uses it to fetch that word
    if (exec && is_at && shifts_out && o_starved) a_starved: assert (!mem_en || feed);
    // 8d. The port is there for others while an instruction waits: with two or more cycles to go
    //     (and right after an `at` that was on time, with three or more to add) nothing is fetched
    if ($past(exec && timed && !fire_at && $signed(dn) <= -2 && !(c_track && pd_ok)) && exec && timed && !(is_br && evA)) a_port: assert (!mem_en || feed);
    if ($past(state == S_FETCH && ontime_q && !(c_track && pd_ok)) && exec && is_at && !at_now && dfield[7:6] != 2'b11 && delta_ir >= 24'd192)
      a_port3: assert (!mem_en || feed);
    if ($past(fire_at && now == tn[23:6] && !(c_track && pd_ok))) a_on: assert (ontime_q);
    //     An instruction that waits for an event or a word leaves the port alone from the start
    if (exec && !timed && !done && !halting) a_portw: assert (!mem_en || feed);
    //     and with something to copy, `feed` leaves no free cycle unused
    if ((exec || state == S_FETCH) && run && c_feed && !tx_full && !tx_feed && y != 24'd0) a_busy: assert (mem_en);
    // 9. one memory access at a time, and never a write outside `st`
    if (mem_we) a_store: assert (is_st);
    // 9b. the host: clearing the sticky flags clears all four; a stopped engine is ready to start again, and its registers stay
    if ($past(clr_sticky)) a_clear: assert ({st_late, st_stuff, st_mm, st_ovf} == 4'd0);
    if ($past(!run)) begin
      a_stop: assert (state == S_HALT && !st_halted);
      a_keep: assert ({pc, link, c, x, y, poly, ctl, p[3], p[2], p[1], p[0]} == $past({pc, link, c, x, y, poly, ctl, p[3], p[2], p[1], p[0]}));
    end
    // 10. what the proof against the instruction set (isa_props.vh) takes for granted
    if (state == S_EXEC) a_inv: assert (delta == delta_ir && !cm_in);
    if (st_halted) a_inv_halted: assert (state == S_HALT);
    c_fire: cover (fire_at && $past(fire_at, 2));
    c_late: cover (st_late);
    c_starved: cover (exec && is_at && shifts_out && o_starved && !dn[17] && feed);
  end
  // 11. a time stamp is forgotten before it could be read as one from the future: an edge that nobody
  //     takes stays for 2^15 to 2^16 cycles.  `epoch` comes every 2^15 cycles (proven in chip_props.vh)
  reg  [14:0] ph;                                // cycles since the last epoch
  always @(posedge clk) ph <= epoch ? 15'd0 : ph + 15'd1;
  always @* assume (epoch == (ph == 15'h7fff));
  genvar gn;
  generate for (gn = 0; gn < 4; gn = gn + 1) begin : g_age
    wire        came = (gn == 0 && c_fine) ? fine_ev : ce[gn];
    reg  [16:0] age;                             // cycles since the last edge
    always @(posedge clk) begin
      age <= came ? 17'd0 : age + 17'd1;
      if (rst_n && pv) begin
        if ($past(came) && $past(run)) a_new: assert (ev_v[gn] && !ev_old[gn]);
        if (ev_v[gn] && !ev_old[gn]) a_young: assert (age <= {2'd0, ph});
        if (ev_v[gn] && ev_old[gn]) a_old: assert (age > {2'd0, ph} && age <= {2'd1, ph});
      end
    end
  end endgenerate
