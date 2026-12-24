// SPDX-License-Identifier: Apache-2.0
// Everything between the blocks: registers, memory port, queues, pins.  The engines, the delay lines,
// the host's SPI port and the memories are cut out, and their outputs are free: whatever they do,
// and whenever they do it, the wiring around them is right.
`default_nettype wire                            // Yosys wants it for names like g_e[f].run; chip.sby makes a misspelt one an error
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* assume (rst_n == !f_init);
  reg [2:0] age = 3'd0;                          // clocks since the reset ended
  always @(posedge clk) if (rstn && age != 3'd7) age <= age + 3'd1;
  reg [2:0] rel = 3'd0;
  always @(posedge clk) rel <= {rel[1:0], rst_n};
  always @* a_reset: assert (rstn == (rst_n & rel[0] & rel[1]));       // ends two clocks after the pin says so

  // --- what the host asked for, by the address map of docs/isa.md
  wire       w_glob = h_wr & ~h_addr[13] & (h_addr[7:4] == 4'd0);
  reg  [1:0] s_run;  reg [3:0] s_flags;  reg s_arm;  reg [63:0] s_snap;
  reg  [17:0] s_now;
  wire [3:0] e_set = fset[3:0] | fset[7:4], e_clr = fclr[3:0] | fclr[7:4];
  integer q;
  always @(posedge clk)
    if (!rstn) begin s_run <= 2'd0; s_flags <= 4'd0; s_arm <= 1'b0; s_snap <= 64'd0; s_now <= 18'd0; end
    else begin
      s_now <= s_now + 18'd1;
      if (w_glob && h_addr[3:0] == 4'd1) s_run <= h_wdata[1:0];
      // setting a flag wins over clearing it, and the host over the engines
      for (q = 0; q < 4; q = q + 1)
        s_flags[q] <= (w_glob && h_addr[3:0] == 4'd3 && h_wdata[q]) ? 1'b1 : (w_glob && h_addr[3:0] == 4'd3 && h_wdata[4 + q]) ? 1'b0
                    : e_set[q] ? 1'b1 : e_clr[q] ? 1'b0 : s_flags[q];
      if (s_arm) s_snap <= e_snap[63:0];
      if (s_arm && e_snap[0] != e_snap[63]) s_arm <= 1'b0;             // the picture shows an edge: keep it
      else if (w_glob && h_addr[3:0] == 4'd5) s_arm <= h_wdata[4];
    end
  // the levels of all inputs, one, two and three clocks ago
  wire [31:0] f_src = {12'hfff, net, 3'b111, ui_in[4:0], uio_in};
  reg  [31:0] src1, src2, src3;
  always @(posedge clk) if (!rstn) begin src1 <= 32'hffffffff; src2 <= 32'hffffffff; src3 <= 32'hffffffff; end
                        else begin src1 <= f_src; src2 <= src1; src3 <= src2; end
  always @* if (rstn) begin
    a_time: assert (now == s_now && (age < 3'd2 || epoch == (s_now[14:0] == 15'd0)));
    a_glob: assert (run == s_run && flags == s_flags && snap_arm == s_arm && snap == s_snap);
    if (~h_addr[13] && h_addr[7:4] == 4'd0)
      case (h_addr[3:0])
        4'd0: a_g0: assert (h_rdata == "VRN2");
        4'd1: a_g1: assert (h_rdata == s_run);
        4'd2: a_g2: assert (h_rdata == s_now);
        4'd3: a_g3: assert (h_rdata == s_flags);
        4'd4: a_g4: assert (h_rdata == src2[19:0]);
        4'd5: a_g5: assert (h_rdata == {s_arm, 4'd0});
        4'd6: a_g6: assert (h_rdata == s_snap[31:0]);
        4'd7: a_g7: assert (h_rdata == s_snap[63:32]);
        default: a_g8: assert (h_rdata == 32'd0);
      endcase
    if (~h_addr[13] && h_addr[7:4] > 4'd2) a_none: assert (h_rdata == 32'd0);
    a_hold: assert (h_fifo == (~h_addr[13] && h_addr[3:0] == 4'd3 && h_addr[7:4] != 4'd0));
  end

  genvar f, fi;
  generate for (f = 0; f < 2; f = f + 1) begin : f_e
    wire       w_reg = h_wr & ~h_addr[13] & (h_addr[7:4] == f + 1);
    wire       w_mem = h_wr & h_addr[13] & (h_addr[10:9] == f), r_mem = h_rd & h_addr[13] & (h_addr[10:9] == f);
    wire [3:0] r     = h_addr[3:0];
    // --- registers: what was written is what the blocks get, and what the host reads back
    reg [23:0] omap;  reg [19:0] imap;  reg [14:0] bmap;  reg [31:0] ocal, ical;  reg [7:0] ent;  reg clr;
    always @(posedge clk)
      if (!rstn) begin
        omap <= 24'h0fffff; imap <= 20'hfffff; bmap <= 15'h7fff; ent <= 8'd0; clr <= 1'b0;
        ocal <= {4'd0, 3'd0, 9'd156, 4'd0, 3'd0, 9'd160}; ical <= {7'd0, 9'd156, 7'd0, 9'd160};
      end else begin
        clr <= w_reg & (r == 4'd2);
        if (w_reg && r == 4'd0)  omap <= h_wdata[23:0];
        if (w_reg && r == 4'd1)  imap <= h_wdata[19:0];
        if (w_reg && r == 4'd4)  ocal <= h_wdata & 32'hf1fff1ff;
        if (w_reg && r == 4'd7)  ical <= h_wdata & 32'h01ff01ff;
        if (w_reg && r == 4'd8)  ent  <= h_wdata[7:0];
        if (w_reg && r == 4'd10) bmap <= h_wdata[14:0];
      end
    // --- the memory port: the engine first, and the host's request in the first cycle it leaves free
    reg        want, want_w, got, there;  reg [8:0] want_a;  reg [31:0] want_d, seen;
    wire       turn = want & ~g_e[f].c_en;
    always @(posedge clk)
      if (!rstn) begin want <= 1'b0; got <= 1'b0; there <= 1'b0; end
      else begin
        if (turn) want <= 1'b0;
        got <= turn & ~want_w;
        if (got) begin seen <= g_e[f].m_q; there <= 1'b1; end
        if (w_mem | r_mem) begin want <= 1'b1; want_w <= w_mem; want_a <= h_addr[8:0]; there <= 1'b0; end
        if (w_mem) want_d <= h_wdata;
      end
    // vn_spi leaves at least 32 SCK periods between two requests, and the engine a free cycle in that time
    always @* if (rstn) assume (!(h_wr & h_rd) && !((w_mem | r_mem) & (want | got)));
    always @* if (rstn) begin
      if (g_e[f].c_en)
        a_engine: assert (g_e[f].m_en && g_e[f].m_we == g_e[f].c_we && g_e[f].m_addr == g_e[f].c_addr &&
                          g_e[f].m_bm == g_e[f].c_bm && g_e[f].m_d == g_e[f].c_din);
      else begin
        a_turn: assert (g_e[f].m_en == want);
        if (want) a_host: assert (g_e[f].m_we == want_w && g_e[f].m_addr == want_a && g_e[f].m_bm == 4'hf);
        if (want & want_w) a_word: assert (g_e[f].m_d == want_d);
      end
      if (there && h_addr[13] && h_addr[10:9] == f) a_read: assert (h_rdata == seen);
      a_asked: assert (want == (g_e[f].hm_wr | g_e[f].hm_rd) && got == g_e[f].hm_got && !(want & got) && !(there & (want | got)) &&
                       (!want || (want_w == g_e[f].hm_wr && want_w != g_e[f].hm_rd && want_a == g_e[f].hm_addr)) &&
                       (!(want & want_w) || want_d == g_e[f].hm_d) && (!there || seen == g_e[f].hm_d));
    end
    if (f == 0) begin : beyond
      always @* if (rstn && h_addr[13] && h_addr[10]) a_beyond: assert (h_rdata == 32'd0);
    end
    // --- the queues
    wire       from_peer = g_e[1 - f].rx_push & g_e[1 - f].rx_peer;
    wire       from_host = w_reg & (r == 4'd3), from_feed = g_e[f].tx_feed;
    // an engine does not push into a full queue (isa_props.vh, a_push); and one writer at a time is the programmer's duty
    reg  o_rx, o_px;
    always @(posedge clk) begin o_rx <= g_e[f].rx_nofit; o_px <= tx_nofit[1 - f]; end
    always @* if (rstn && g_e[f].rx_push) assume (age != 3'd0 && !(g_e[f].rx_peer ? o_px : o_rx));
    always @* if (rstn) begin
      a_push: assert (g_e[f].tx_push == (from_feed | from_peer | from_host));
      if (from_feed) a_feed: assert (g_e[f].tx_d == g_e[f].m_q);
      else if (from_peer) a_peer: assert (g_e[f].tx_d == g_e[1 - f].rx_d);
      else if (from_host) a_send: assert (g_e[f].tx_d == h_wdata);
      a_recv: assert (g_e[f].rx_mine == (g_e[f].rx_push & ~g_e[f].rx_peer) &&
                      g_e[f].rx_pop == (h_ack & ~h_addr[13] & (h_addr[7:4] == f + 1) & (r == 4'd3)));
      a_clear: assert (g_e[f].fclrp == clr);
      // whatever an engine pushes finds room; and it is told "full" only if there is none, or a word on its way takes the last place
      a_room: assert (!(g_e[f].rx_mine & g_e[f].rx_full));
      a_full: assert (g_e[f].rx_nofit == (g_e[f].rx_cnt + g_e[f].rx_mine >= 3'd4));
      a_pfull: assert (tx_nofit[1 - f] == (g_e[1 - f].tx_cnt + (g_e[f].rx_push & g_e[f].rx_peer) >= 3'd4));
      if (from_peer & ~from_feed) a_proom: assert (!g_e[f].tx_full || past_other);
    end
    // the target queue can only have filled up in the meantime if somebody else wrote to it
    reg past_other;
    always @(posedge clk) past_other <= from_feed | from_host;
    // --- what the host reads
    always @* if (rstn && ~h_addr[13] && h_addr[7:4] == f + 1)
      case (r)
        4'd0: a_r0: assert (h_rdata == omap);
        4'd1: a_r1: assert (h_rdata == imap);
        4'd2: a_r2: assert (h_rdata == {g_e[f].status[31:24], 1'b0, g_e[f].rx_cnt, 1'b0, g_e[f].tx_cnt, g_e[f].status[15:0]});
        4'd3: a_r3: assert (h_rdata == g_e[f].rx_q);
        4'd4: a_r4: assert (h_rdata == ocal);
        4'd5: a_r5: assert (h_rdata == {g_e[f].cpol, 1'b0, g_e[f].cal_b, 1'b0, g_e[f].cal_a});
        4'd6: a_r6: assert (h_rdata == g_e[f].ft);
        4'd7: a_r7: assert (h_rdata == ical);
        4'd8: a_r8: assert (h_rdata == ent);
        4'd9: a_r9: assert (h_rdata == g_e[f].dbg_t);
        4'd10: a_r10: assert (h_rdata == bmap);
        default: a_r11: assert (h_rdata == 32'd0);
      endcase
    // --- what the engine and its delay lines get
    always @* if (rstn) begin
      a_maps: assert ({g_e[f].od, g_e[f].om} == omap && g_e[f].im == imap && g_e[f].bm == bmap);
      a_run:  assert (run[f] == s_run[f] && g_e[f].entry == ent && flags == s_flags);
      a_ical: assert ({7'd0, g_e[f].ci_f, 7'd0, g_e[f].ci_r} == ical);
      a_ocal: assert ({g_e[f].tr_f, 3'd0, g_e[f].co_f, g_e[f].tr_r, 3'd0, g_e[f].co_r} == ocal);
      a_raw:  assert (raw32[g_e[f].im[4:0]] == f_src[imap[4:0]]);                      // straight from the pad, for the delay line
    end
    for (fi = 0; fi < 4; fi = fi + 1) begin : in
      always @* if (rstn) a_in: assert (g_e[f].i_now[fi] == src2[imap[5*fi +: 5]] && g_e[f].i_prev[fi] == src3[imap[5*fi +: 5]]);
    end
    // --- its seven outputs, all with one clock of delay: number, level, driven, open drain
    reg [5:0] l1;  reg [4:0] e1;
    always @(posedge clk) if (!rstn) begin l1 <= 6'h3f; e1 <= 5'd0; end
                          else begin l1 <= {g_e[f].b_lvl, g_e[f].o_lvl[3:1]}; e1 <= {g_e[f].b_oe, g_e[f].o_oe}; end
    wire [6:0]  lv = {l1, g_e[f].y0}, en = {{3{e1[4]}}, e1[3:0]}, od = {{3{omap[20]}}, omap[23:20]};
    wire [34:0] to = {bmap, omap[19:0]};
  end endgenerate

  // --- pads.  A pin that is open drain lets go instead of driving high; where several meet, a low wins
  wire [13:0] p_lv = {f_e[1].lv, f_e[0].lv}, p_en = {f_e[1].en, f_e[0].en}, p_od = {f_e[1].od, f_e[0].od};
  wire [69:0] p_to = {f_e[1].to, f_e[0].to};
  genvar pb, pa;
  generate for (pb = 0; pb < 20; pb = pb + 1) begin : pad
    wire [13:0] mine, low, high;
    for (pa = 0; pa < 14; pa = pa + 1) begin : pin
      assign mine[pa] = p_to[5*pa +: 5] == pb;
      assign low[pa]  = mine[pa] & p_en[pa] & ~p_lv[pa];
      assign high[pa] = mine[pa] & p_en[pa] & p_lv[pa] & ~p_od[pa];
    end
    if (pb < 8) begin : io
      always @* if (rstn) begin
        a_oe:  assert (uio_oe[pb] == |{low, high});
        if (uio_oe[pb]) a_lvl: assert (uio_out[pb] == ~|low);
      end
    end else if (pb < 14) begin : o                                    // output only: the level shows even if the pin is off
      always @* if (rstn) a_uo: assert (uo_out[pb - 8] == ~|(mine & ~p_lv));
    end else if (pb >= 16) begin : n
      always @* if (rstn) a_net: assert (net[pb - 16] == ~|low);
    end
  end endgenerate
  always @* if (rstn) a_uo67: assert (uo_out[7] == miso && uo_out[6] == (g_e[0].rx_cnt != 0 || g_e[1].rx_cnt != 0));

  always @(posedge clk) if (age == 3'd7) begin
    c_meet: cover (pad[3].low != 0 && pad[3].high != 0);
    c_wait: cover (f_e[1].want && f_e[1].want_w && $past(f_e[1].want, 3));
    c_peer: cover (f_e[0].from_peer && g_e[0].tx_cnt == 3'd3);
    c_last: cover (g_e[0].rx_nofit && g_e[0].rx_cnt == 3'd3);
  end
