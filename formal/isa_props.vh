// SPDX-License-Identifier: Apache-2.0
// The engine against its instruction set.  Included into vn_engine when VN_ISA is defined.
//
// isa_step is sw/vernier/model.py, the instruction set written as a plain Python program,
// translated into logic by isa2v.py.  Three clock cycles are enough to compare the two:
//
//   cycle 0   any instruction, in any state and with any inputs, is in its execute cycle
//   cycle 1   its result is in the registers and on the pins; `in` commits, `ld` gets its word
//   cycle 2   everything has settled: this can be the next instruction's execute cycle
//
// The state in cycle 0 is not the one after a reset.  It is completely free, except for the
// invariants below, which engine.sby proves for every cycle since reset.  So what holds here
// holds for every instruction of every program: either it completes, and the registers, the
// pins, the queues and the memory port are what the model says, or it waits, and the engine
// is as it was.  Four things go on beside the instruction.  They are specified here (see
// "beside the instruction") and added to the model's answer: autopull takes a word, `feed`
// advances X and Y, clock recovery nudges T, and a long wait drags T along.
  reg [1:0] cyc = 2'd0;
  always @(posedge clk) if (cyc != 2'd3) cyc <= cyc + 2'd1;
  reg [17:0] now_q;
  always @(posedge clk) now_q <= now;
  always @* if (cyc != 2'd0) assume (now == now_q + 18'd1);
  always @* assume (rst_n && run && !clr_sticky);          // stopping an engine: a_release in engine_props.vh

  // --- proven in engine.sby
  wire [21:0] p_ir     = p[dfield[5:4]];
  wire [23:0] delta_ir = (dfield[7:6] == 2'b00) ? {12'd0, dfield[5:0], 6'd0} : (dfield[7:6] == 2'b01) ? {15'd0, dfield[5:0], 3'd0}
                       : (dfield[7:6] == 2'b10) ? {2'd0, p_ir >> dfield[3:1]} : {2'd0, p_ir} + {{14{dfield[3]}}, dfield[3:0], 6'd0};
  always @* begin
    if (state == S_EXEC) assume (delta == delta_ir && !cm_in);
    if (far_q && exec && timed) assume (dn[17] && !fire_at && !tmo);
    if (st_halted) assume (state == S_HALT);
  end

  // --- cycle 0: the state the instruction starts from, and what it can see
  localparam A = 8 + 8 + 24 + 16 + 24 + 24 + 32 * 4 + 24 + 88 + 6 + 6 + 3 + 1 + 1 + 1 + 1 + 7 + 5 + 5;
  wire [A-1:0] arch = {pc, link, t, c, x, y, osr, isr, crc_e, poly, ctl, p[3], p[2], p[1], p[0], ocnt, icnt, runlen, runbit,
                       lastb, lastout, lastraw, b_lvl, o_lvl, b_oe, o_oe, st_late, st_stuff, st_mm, st_ovf, st_halted};
  reg  [A-1:0] s, s1;                                      // in cycle 0 and in cycle 1
  reg  [31:0]  s_ir, s_tx, s_mem, s_din;
  reg  [17:0]  s_now;
  reg  [8:0]   s_addr;
  reg  [3:0]   s_level, s_before, s_flags, s_bm;
  reg  [1:0]   s_ev, s_pol, s_evold, s_st;
  reg  [47:0]  s_evt;
  reg  [7:0]   s_entry;
  reg          s_txe, s_rxf, s_pxf, s_rxf1, s_pxf1, s_look, s_evA, s_done, s_en, s_we, s_pop, s_cm, s_epoch, s_fz;
  reg          feed0, feed1, s_fq, s_txf, txe1, pdv0, pdv1;
  reg  [31:0]  tx1;
  reg  [23:0]  pde0, pde1;
  reg  [5:0]   s_frac, s_ff, frac1;
  reg  [1:0]   st1, s_new, s_newpol, ev1, pol1;
  reg  [47:0]  evt1;
  reg          s_fine;
  reg  [23:0]  s_finet;
  // a synchronised level that changed between the last cycle and this one: the edge is taken to lie midway
  wire [17:0]  s_before1 = s_now - 18'd1;
  wire [23:0]  s_mid  = {s_before1, 6'd32};
  wire [47:0]  s_newt = {s_mid, s_fine ? s_finet : s_mid};
  reg          push1, peer1, feed_q1;
  reg  [31:0]  word1, ir1;
  reg  [3:0]   set1, clr1;
  always @(posedge clk) begin
    if (cyc == 2'd0) begin
      s <= arch; s_ir <= ir; s_now <= now; s_st <= state; s_cm <= cm_in;
      s_entry <= entry; s_evA <= evA;
      s_level <= i_now; s_flags <= flags; s_tx <= tx_data; s_txe <= tx_empty; s_rxf <= rx_full; s_pxf <= px_full;
      s_ev <= ev_v[1:0]; s_pol <= ev_p[1:0]; s_evt <= {ev_t[1], ev_t[0]}; s_evold <= ev_old[1:0]; s_epoch <= epoch;
      s_new <= {i_now[1] != i_prev[1], ctl[15] ? fine_ev : i_now[0] != i_prev[0]}; s_newpol <= {i_now[1], ctl[15] ? fine_pol : i_now[0]};
      s_fine <= ctl[15]; s_finet <= fine_t;
      s_done <= exec & (done | halting); s_en <= mem_en; s_we <= mem_we; s_addr <= mem_addr; s_bm <= mem_bm; s_din <= mem_din;
      s_pop <= tx_pop; s_frac <= o_frac; s_ff <= fine_frac; s_fz <= fine_zero;
      feed0 <= feed; s_fq <= tx_feed; s_txf <= tx_full; pdv0 <= pd_v; pde0 <= pd_e;
      s_mem <= mem_dout;
    end
    if (cyc == 2'd1) begin
      s1 <= arch; st1 <= state; ir1 <= ir; s_before <= i_prev; s_look <= ctl[15] ? fine_bit : i_prev[0]; s_rxf1 <= rx_full; s_pxf1 <= px_full;
      frac1 <= o_frac; push1 <= rx_push; peer1 <= rx_peer; word1 <= rx_data; set1 <= flag_set; clr1 <= flag_clr;
      feed_q1 <= tx_feed;
      ev1 <= ev_v[1:0]; pol1 <= ev_p[1:0]; evt1 <= {ev_t[1], ev_t[0]};
      feed1 <= feed; tx1 <= tx_data; txe1 <= tx_empty; pdv1 <= pd_v; pde1 <= pd_e;
      if (s_st == S_EXEC) s_mem <= mem_dout;               // the word that `ld` asked for in cycle 0
    end
  end
  wire         x_at  = s_ir[31] == 1'b0, x_br = s_ir[31:30] == 2'b10, x_dat = s_ir[31:30] == 2'b11;
  wire         x_ld  = x_dat & (s_ir[29:26] == D_LD), x_st = x_dat & (s_ir[29:26] == D_ST);
  wire         x_exec = s_st == S_EXEC;

  // --- the model's answer
  wire [7:0]   a_pc, a_link;  wire [23:0] a_t, a_x, a_y, a_ctl;  wire [15:0] a_c;
  wire [31:0]  a_osr, a_isr, a_crc, a_poly;  wire [87:0] a_p;  wire [5:0] a_ocnt, a_icnt;  wire [2:0] a_run;
  wire         a_runbit, a_last, a_lastout, a_lastraw, a_late, a_stuff, a_mm, a_ovf, a_halted;
  wire [6:0]   a_lvl;  wire [4:0] a_oe;
  assign {a_pc, a_link, a_t, a_c, a_x, a_y, a_osr, a_isr, a_crc, a_poly, a_ctl, a_p, a_ocnt, a_icnt, a_run, a_runbit,
          a_last, a_lastout, a_lastraw, a_lvl, a_oe, a_late, a_stuff, a_mm, a_ovf, a_halted} = s;
  wire signed [1:0]  m_ok, m_runbit, m_last, m_lastout, m_lastraw, m_late, m_stuff, m_mm, m_ovf, m_halted;
  wire signed [1:0]  m_l0, m_l1, m_l2, m_l3, m_l4, m_l5, m_l6, m_e0, m_e1, m_e2, m_e3, m_e4;
  wire signed [39:0] m_now, m_pc, m_link, m_t, m_c, m_x, m_y, m_osr, m_isr, m_crc, m_poly, m_ctl, m_p0, m_p1, m_p2, m_p3;
  wire signed [39:0] m_ocnt, m_icnt, m_run;
  wire signed [39:0] m_took, m_gave, m_gpeer, m_gword, m_acted, m_frac, m_loaded, m_stored, m_a, m_v, m_lanes, m_on, m_off, m_ed0, m_ed1;
  isa_step u_isa (
    .now(s_now), .pc(a_pc), .link(a_link), .t(a_t), .c(a_c), .x(a_x), .y(a_y), .osr(a_osr), .isr(a_isr), .crc(a_crc),
    .poly(a_poly), .ctl(a_ctl), .p(a_p), .ocnt(a_ocnt), .icnt(a_icnt), .run(a_run), .runbit(a_runbit), .last(a_last),
    .lastout(a_lastout), .lastraw(a_lastraw), .lvl(a_lvl), .oe(a_oe), .late(a_late), .stufferr(a_stuff), .mismatch(a_mm),
    .overflow(a_ovf), .halted(a_halted), .ir(s_ir), .mem_q(s_mem), .tx_word(s_tx), .tx_there(~s_txe),
    .rx_full(x_at ? s_rxf1 : s_rxf), .px_full(x_at ? s_pxf1 : s_pxf),     // autopush happens in cycle 1
    .level(s_level), .before(s_before), .look({s_before[3:1], s_look}), .flags(s_flags),
    .edge_there(s_ev), .edge_rising(s_pol), .edge_time(s_evt),
    .n_ok(m_ok), .n_now(m_now), .n_pc(m_pc), .n_link(m_link), .n_t(m_t), .n_c(m_c), .n_x(m_x), .n_y(m_y), .n_osr(m_osr),
    .n_isr(m_isr), .n_crc(m_crc), .n_poly(m_poly), .n_ctl(m_ctl), .n_p_0(m_p0), .n_p_1(m_p1), .n_p_2(m_p2), .n_p_3(m_p3),
    .n_ocnt(m_ocnt), .n_icnt(m_icnt), .n_run(m_run), .n_runbit(m_runbit), .n_last(m_last), .n_lastout(m_lastout),
    .n_lastraw(m_lastraw), .n_lvl_0(m_l0), .n_lvl_1(m_l1), .n_lvl_2(m_l2), .n_lvl_3(m_l3), .n_lvl_4(m_l4), .n_lvl_5(m_l5),
    .n_lvl_6(m_l6), .n_oe_0(m_e0), .n_oe_1(m_e1), .n_oe_2(m_e2), .n_oe_3(m_e3), .n_oe_4(m_e4), .n_late(m_late),
    .n_stufferr(m_stuff), .n_mismatch(m_mm), .n_overflow(m_ovf), .n_halted(m_halted), .n_took(m_took), .n_gave(m_gave),
    .n_gave_peer(m_gpeer), .n_gave_word(m_gword), .n_acted(m_acted), .n_frac(m_frac), .n_loaded(m_loaded),
    .n_stored(m_stored), .n_mem_a(m_a), .n_mem_v(m_v), .n_mem_lanes(m_lanes), .n_flag_on(m_on), .n_flag_off(m_off),
    .n_edge0_done(m_ed0), .n_edge1_done(m_ed1));
  wire         m_done = m_ok[0] & (m_now[17:0] == s_now + ((x_ld | x_st) ? 18'd3 : 18'd2));   // it completes in cycle 0
  wire [6:0]   m_lvl  = {m_l6[0], m_l5[0], m_l4[0], m_l3[0], m_l2[0], m_l1[0], m_l0[0]};
  wire [4:0]   m_oe   = {m_e4[0], m_e3[0], m_e2[0], m_e1[0], m_e0[0]};
  // an instruction that gives T a value wins over a correction in the same cycle; one that moves T on takes it along
  wire         t_set  = (x_br & (s_ir[29:27] == B_WAIT) & s_ir[20] & s_evA)
                      | (x_br & (s_ir[29:27] == B_WAITE) & s_ir[14]) | (x_br & (s_ir[29:27] == B_SYS) & s_ir[26])
                      | (x_dat & (s_ir[29:26] == D_PULL) & s_ir[24] & m_took[0])
                      | (x_dat & ((s_ir[29:26] == D_LDI) | (s_ir[29:26] == D_ALU)) & (s_ir[25:22] == 4'd13));

  // --- beside the instruction
  wire [7:0]   b_pc, b_link;  wire [23:0] b_t, b_x, b_y, b_ctl;  wire [15:0] b_c;
  wire [31:0]  b_osr, b_isr, b_crc, b_poly;  wire [87:0] b_p;  wire [5:0] b_ocnt, b_icnt;  wire [23:0] b_rest;
  assign {b_pc, b_link, b_t, b_c, b_x, b_y, b_osr, b_isr, b_crc, b_poly, b_ctl, b_p, b_ocnt, b_icnt, b_rest} = s1;
  // autopull: whenever OSR has run empty and a word is there, except while a data instruction or `ld` has the registers
  wire         refill0 = ((s_st == S_FETCH) | (x_exec & ~x_dat)) & a_ctl[9] & (a_ocnt == 6'd0) & ~s_txe;
  wire         refill1 = (st1 == S_FETCH) & b_ctl[9] & (b_ocnt == 6'd0) & ~txe1;
  // clock recovery: the time from T to an edge, brought into one period; half a period is where it should be
  wire signed [23:0] ph0 = pde0, ph1 = pde1;
  wire signed [23:0] per0 = {2'd0, a_p[21:0]}, per1 = {2'd0, b_p[21:0]};
  wire         trk0 = a_ctl[11] & pdv0 & (ph0 >= 0) & (ph0 < per0) & (s_st != S_HALT);
  wire         trk1 = b_ctl[11] & pdv1 & (ph1 >= 0) & (ph1 < per1);
  wire signed [23:0] err0 = ph0 - (per0 >>> 1), err1 = ph1 - (per1 >>> 1);
  wire signed [23:0] adj0 = err0 >>> a_ctl[18:17], adj1 = err1 >>> b_ctl[18:17];
  // a wait that lasts longer than 2^16 cycles takes T along, so that "later than T" keeps its meaning
  wire [17:0]  behind = s_now - a_t[23:6];
  wire         drag0 = x_exec & ~m_done & (behind[17:16] == 2'b01);

  function [A-1:0] beside(input [A-1:0] v, input rf, input [31:0] w, input fd, input tk, input [23:0] adj, input dg);
    reg [7:0] f_pc, f_link; reg [23:0] f_t, f_x, f_y, f_ctl; reg [15:0] f_c; reg [31:0] f_osr, f_isr, f_crc, f_poly;
    reg [87:0] f_p; reg [5:0] f_ocnt, f_icnt; reg [23:0] f_rest;
    begin
      {f_pc, f_link, f_t, f_c, f_x, f_y, f_osr, f_isr, f_crc, f_poly, f_ctl, f_p, f_ocnt, f_icnt, f_rest} = v;
      if (rf) begin f_osr = w; f_ocnt = (f_ctl[1:0] == 2'd0) ? 6'd8 : (f_ctl[1:0] == 2'd1) ? 6'd16 : 6'd32; end
      if (fd) begin f_x = f_x + 24'd4; f_y = f_y - 24'd1; end
      if (tk) f_t = f_t + adj;
      else if (dg) f_t = f_t + 24'd64;
      beside = {f_pc, f_link, f_t, f_c, f_x, f_y, f_osr, f_isr, f_crc, f_poly, f_ctl, f_p, f_ocnt, f_icnt, f_rest};
    end
  endfunction
  localparam TLO = A - 8 - 8 - 24;                         // where T is in the vector
  wire [A-1:0] m_arch = {m_pc[7:0], m_link[7:0], m_t[23:0], m_c[15:0], m_x[23:0], m_y[23:0], m_osr[31:0], m_isr[31:0], m_crc[31:0],
                         m_poly[31:0], m_ctl[23:0], m_p3[21:0], m_p2[21:0], m_p1[21:0], m_p0[21:0], m_ocnt[5:0], m_icnt[5:0],
                         m_run[2:0], m_runbit[0], m_last[0], m_lastout[0], m_lastraw[0], m_lvl, m_oe, m_late[0], m_stuff[0],
                         m_mm[0], m_ovf[0], m_halted[0]};
  wire [A-1:0] m_two  = beside(beside(m_arch, refill0, s_tx, feed0, trk0 & ~t_set, adj0, 1'b0), refill1, tx1, feed1, trk1, adj1, 1'b0);
  wire [A-1:0] m_wait = beside(s, refill0, s_tx, feed0, trk0, adj0, drag0);
  // after a halt T follows the clock: leave it out
  wire [A-1:0] mask   = {A{1'b1}} ^ ({{(A-24){1'b0}}, {24{m_halted[0]}}} << TLO);

  // --- which part of the instruction set this run looks at: together, the five cover every cycle
  always @* if (cyc == 2'd0) begin
`ifdef ISA_AT
    assume (state == S_EXEC && is_at);
`elsif ISA_BR
    assume (state == S_EXEC && is_br);
`elsif ISA_ALU
    assume (state == S_EXEC && is_dat && op != D_LD && op != D_ST);
`elsif ISA_MEM
    assume (state == S_EXEC && is_dat && (op == D_LD || op == D_ST));
`elsif ISA_IDLE
    assume (state != S_EXEC);
`endif
  end

  wire         look = cyc == 2'd2;
  always @* if (look && x_exec) begin
    a_done: assert (s_done == m_done);                     // completes in the same cycle, or waits for the same thing
    if (m_done) begin
      a_regs:  assert ((arch & mask) == (m_two & mask));   // every register, two cycles on
      a_pins:  assert (s1[16:5] == {m_lvl, m_oe});         // the pins, already after one
      a_frac:  assert (frac1 == (m_acted[0] ? m_frac[5:0] : s_frac));
      if (m_acted[0]) a_line: assert ((s_fz ? 6'd0 : s_ff) == m_frac[5:0]);           // the instant for the input line
      a_state: assert (state == (m_halted[0] ? S_HALT : (x_ld | x_st) ? S_FETCH : S_EXEC));
    end else begin
      a_wait:  assert (s1 == m_wait && frac1 == s_frac && st1 == S_EXEC && ir1 == s_ir);
    end
    // queues: `push` delivers in cycle 1, autopush in cycle 2, and nothing else does
    a_push:  assert ((x_at ? rx_push : push1) == (m_done & m_gave[0]));
    a_push0: assert (!(x_at ? push1 : rx_push));
    if (m_done && m_gave[0]) a_word: assert ((x_at ? {rx_peer, rx_data} : {peer1, word1}) == {m_gpeer[0], m_gword[31:0]});
    a_pull:  assert (s_pop == ((m_done & m_took[0]) | refill0) && !(s_pop & s_txe));
    a_flags: assert ({set1, clr1} == (m_done ? {m_on[3:0], m_off[3:0]} : 8'd0));
    // memory port
    a_we:    assert (s_we == (m_done & m_stored[0]));
    if (m_done && (m_stored[0] || m_loaded[0])) a_addr: assert (s_en && s_addr == m_a[8:0]);
    if (m_done && m_stored[0]) begin
      a_lanes: assert (s_bm == m_lanes[3:0]);
      a_data:  assert (((s_din ^ m_v[31:0]) & {{8{s_bm[3]}}, {8{s_bm[2]}}, {8{s_bm[1]}}, {8{s_bm[0]}}}) == 32'd0);
    end
  end
  // what the engine shows to the outside
  always @* begin
    a_status: assert (status == {st_halted, state, 16'd0, lastb, st_ovf, st_mm, st_stuff, st_late, pc});
    a_out:    assert (dbg_t == t && fine_out == ctl[14]);
  end
  // the model's registers never need more bits than the engine's have
  always @* if (look && x_exec && m_ok[0])
    a_range: assert (m_isr[39:32] == 8'd0 && m_osr[39:32] == 8'd0 && m_crc[39:32] == 8'd0 && m_poly[39:32] == 8'd0 &&
                     m_t[39:24] == 16'd0 && m_x[39:24] == 16'd0 && m_y[39:24] == 16'd0 && m_ctl[39:24] == 16'd0 &&
                     m_c[39:16] == 24'd0 && m_pc[39:8] == 32'd0 && m_link[39:8] == 32'd0 && m_run[39:3] == 37'd0 &&
                     m_ocnt[39:6] == 34'd0 && m_icnt[39:6] == 34'd0 && m_p0[39:22] == 18'd0 && m_p1[39:22] == 18'd0 &&
                     m_p2[39:22] == 18'd0 && m_p3[39:22] == 18'd0);

  // --- every cycle, whether an instruction executes in it or not
  // the edge store: an edge is forgotten when an instruction took it, when it is old, and at a start; a new one always gets in
  wire [1:0]   gone = {x_exec & m_done & m_ed1[0], x_exec & m_done & m_ed0[0]} | ({2{s_epoch}} & s_evold) | {2{s_st == S_HALT & ~a_halted}};
  always @* if (look) begin
    a_edge: assert (ev1 == (s_new | (s_ev & ~gone)));
    a_edges: assert ((s_new[0] ? {pol1[0], evt1[23:0]} == {s_newpol[0], s_newt[23:0]} : {pol1[0], evt1[23:0]} == {s_pol[0], s_evt[23:0]}) &&
                     (s_new[1] ? {pol1[1], evt1[47:24]} == {s_newpol[1], s_newt[47:24]} : {pol1[1], evt1[47:24]} == {s_pol[1], s_evt[47:24]}));
    // what the engine takes for the next instruction is the word at `pc`: it was asked for one cycle earlier
    if (st1 == S_FETCH) a_fetch: assert (s_en && !s_we && s_addr == {1'b0, s1[A-1 -: 8]});
    if (s_st == S_FETCH) a_ir: assert (st1 == S_EXEC && ir1 == s_mem);
    if (s_st == S_MEM) a_mem: assert (st1 == S_FETCH);
    if ((s_st == S_FETCH || s_st == S_MEM && s_ir[29:26] == D_ST) && !s_cm)      // the others were looked at from cycle 0 of `at` and `ld`
      a_idle: assert (s1 == m_wait && frac1 == s_frac && !push1 && {set1, clr1} == 8'd0);
    // `feed`: a read at X, and the word goes to the TX queue in the next cycle, if there is one to copy and room for it
    a_feedq: assert (feed_q1 == feed0);
    if (feed0) a_feed: assert (s_en && !s_we && s_addr == a_x[10:2] && a_y != 24'd0 && a_ctl[21] && !s_txf && !s_fq && s_st != S_HALT && s_st != S_MEM);
    // the phase detector takes every edge of i0, and brings it into range by one period per cycle
    a_phase: assert (pdv1 == (a_ctl[11] & (s_new[0] | (pdv0 & ~((ph0 >= 0) & (ph0 < per0))))));
    if (a_ctl[11] && s_new[0]) a_ph_new: assert (pde1 == s_newt[23:0] - a_t);
    else if (pdv1) a_ph_step: assert (ph1 == (ph0 < 0 ? ph0 + per0 : ph0 - per0));
    if (s_st == S_HALT && !a_halted && !s_cm)                                   // a start: the registers keep what the last program left
      a_start: assert (st1 == S_FETCH && s1 == {s_entry, a_link, {s_now, 6'd0}, a_c, a_x, a_y, a_osr, a_isr, a_crc, a_poly, 24'd0, a_p,
                       12'd0, a_run, a_runbit, a_last, a_lastout, a_lastraw, 7'h7f, 5'd0, a_late, a_stuff, a_mm, a_ovf, 1'b0});
    if (s_st == S_HALT && a_halted && !s_cm)
      a_stay:  assert (st1 == S_HALT && s1 == {a_pc, a_link, {s_now, 6'd0}, a_c, a_x, a_y, a_osr, a_isr, a_crc, a_poly, a_ctl, a_p,
                       a_ocnt, a_icnt, a_run, a_runbit, a_last, a_lastout, a_lastraw, a_lvl, a_oe, a_late, a_stuff, a_mm, a_ovf, 1'b1});
  end
  // nothing above is empty talk: each of these can happen
  always @* if (look && x_exec) begin
    v_wait: cover (!m_done && !m_ok[0]);                                      // waits for an event or a word
    v_early: cover (!m_done && m_ok[0]);                                       // waits for its deadline
    v_passed: cover (m_done && x_at && !a_late && m_late[0]);
    v_stop: cover (m_done && x_at && m_halted[0]);
    v_x4: cover (m_done && x_at && a_ctl[22] && s_ir[13] && s_ir[12] && m_isr[3:0] == 4'h6 && m_lvl[6:4] == 3'd5);
    v_auto: cover (m_done && x_at && m_gave[0] && m_gpeer[0]);                // autopush to the other engine
    v_stuff: cover (m_done && x_at && s_ir[13:12] == 2'b11 && a_run == 3'd6 && !m_stuff[0] && m_run[2:0] == 3'd1);
    v_edge: cover (m_done && x_br && m_ed1[0] && s_ir[20]);
    v_limit: cover (m_done && x_br && s_ir[29:27] == B_WAIT && s_ir[19] && !s_evA);
    v_second: cover (m_done && x_br && s_ir[29:27] == B_WAITE && m_ed0[0] && m_pc[7:0] == s_ir[7:0] && s_ir[7:0] != a_pc + 8'd1);
    v_load: cover (m_done && x_ld && !s_ir[24] && a_x[1:0] == 2'd3 && m_osr[31:0] == 32'ha5);
    v_beside: cover (m_done && x_at && refill1 && feed1 && trk0 && trk1);
  end
