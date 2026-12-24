// SPDX-License-Identifier: Apache-2.0
// Vernier: a protocol engine that keeps time in 1/64ths of a clock cycle.
`default_nettype none
module tt_um_conboy_vernier (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
  localparam NE = 2;

  // reset: asserted at once, released on a clock edge
  /* verilator lint_off SYNCASYNCNET */
  reg [1:0] rs;
  /* verilator lint_on SYNCASYNCNET */
  always @(posedge clk or negedge rst_n) if (!rst_n) rs <= 2'b00; else rs <= {rs[0], 1'b1};
  wire rstn = rs[1];

  reg [17:0] now;
  reg        epoch;
  always @(posedge clk or negedge rstn)
    if (!rstn) begin now <= 18'd0; epoch <= 1'b0; end
    else begin now <= now + 18'd1; epoch <= &now[14:0]; end

  // ---- host port -------------------------------------------------------------
  wire        h_wr, h_rd, h_ack;
  wire [14:0] h_addr;
  wire [31:0] h_wdata;
  reg  [31:0] h_rdata;
  wire        miso;
  wire        h_fifo = ~h_addr[13] & (h_addr[3:0] == 4'd3) & (h_addr[7:4] != 4'd0);
  vn_spi u_spi (.clk(clk), .rst_n(rstn), .sck(ui_in[5]), .cs_n(ui_in[6]), .mosi(ui_in[7]),
                .miso(miso), .addr(h_addr), .wr(h_wr), .wdata(h_wdata), .rd_req(h_rd),
                .rdata(h_rdata), .rd_ack(h_ack), .hold_addr(h_fifo));
  // address map: 0x2000 + 512*e + word: memory of engine e
  //              0x0000 + r: global registers; 0x0010*(e+1) + r: engine e
  wire is_mem  = h_addr[13];
  wire is_glob = ~h_addr[13] & (h_addr[7:4] == 4'd0);

  reg  [NE-1:0] run;
  reg  [3:0]  flags;
  reg         snap_arm;
  reg  [63:0] snap;

  // ---- pads ------------------------------------------------------------------
  // input sources: 0-7 uio, 8-12 ui[4:0], 16-19 internal nets, others read 1
  wire [3:0]  net;
  wire [19:0] src = {net, 3'b111, ui_in[4:0], uio_in};
  reg  [19:0] sy1, sy2, sy3;
  always @(posedge clk or negedge rstn)
    if (!rstn) begin sy1 <= 20'hfffff; sy2 <= 20'hfffff; sy3 <= 20'hfffff; end
    else begin sy1 <= src; sy2 <= sy1; sy3 <= sy2; end
  wire [31:0] raw32 = {12'hfff, src};
  wire [31:0] sy2_32 = {12'hfff, sy2};
  wire [31:0] sy3_32 = {12'hfff, sy3};

  // engine outputs: o0-o3, then the bus pins b1-b3
  localparam NO = 7;
  wire [NO*NE-1:0]   pin_lvl, pin_oe, pin_od;
  wire [5*NO*NE-1:0] osel;
  wire [4*NE-1:0]  fset, fclr;
  wire [NE-1:0]    rx_ne;
  wire [32*NE-1:0] e_rdata;
  wire [64*NE-1:0] e_snap;
  wire [NE-1:0]    e_edge;
  wire [NE-1:0]    peer_push, tx_nofit;    // words from one engine to the other's TX queue
  wire [32*NE-1:0] e_push;

  genvar e, i;
  generate
    for (e = 0; e < NE; e = e + 1) begin : g_e
      wire sel_reg = ~h_addr[13] & (h_addr[7:4] == e + 1);
      wire sel_mem = h_addr[13] & (h_addr[10:9] == e);
      localparam PEER = NE - 1 - e;
      reg [19:0] om;  reg [3:0] od;
      reg [14:0] bm;
      reg [19:0] im;
      reg [8:0]  co_r, co_f, ci_r, ci_f;    // taps per clock: output and input line, rising and falling
      reg [3:0]  tr_r, tr_f;                // extra taps on the output line
      reg [7:0]  entry;
      reg        fclrp;
      always @(posedge clk or negedge rstn)
        if (!rstn) begin
          om <= {20{1'b1}}; od <= 4'd0; im <= {20{1'b1}}; entry <= 8'd0; fclrp <= 1'b0;
          bm <= {15{1'b1}};
          co_r <= 9'd160; co_f <= 9'd156; ci_r <= 9'd160; ci_f <= 9'd156;
          tr_r <= 4'd0; tr_f <= 4'd0;
        end else begin
          fclrp <= 1'b0;
          if (h_wr & sel_reg)
            case (h_addr[3:0])
              4'd0: {od, om} <= h_wdata[23:0];
              4'd1: im <= h_wdata[19:0];
              4'd2: fclrp <= 1'b1;
              4'd4: {tr_f, co_f, tr_r, co_r} <= {h_wdata[31:28], h_wdata[24:16], h_wdata[15:12], h_wdata[8:0]};
              4'd7: {ci_f, ci_r} <= {h_wdata[24:16], h_wdata[8:0]};
              4'd8: entry <= h_wdata[7:0];
              4'd10: bm <= h_wdata[14:0];
              default: ;
            endcase
        end
      assign osel[5*NO*e+:5*NO] = {bm, om};
      assign pin_od[NO*e+:NO]   = {{3{od[0]}}, od};

      // FIFOs
      wire [31:0] m_q;
      wire [31:0] tx_q, rx_d, rx_q;
      wire        tx_empty, tx_full, tx_pop, rx_empty, rx_full, rx_push;
      wire [2:0]  tx_cnt, rx_cnt;
      wire        tx_feed, rx_peer;
      // three things may fill the TX queue, one at a time: the host, `feed`, the other engine
      wire        tx_push = tx_feed | peer_push[PEER] | (h_wr & sel_reg & h_addr[3:0] == 4'd3);
      wire [31:0] tx_d    = tx_feed ? m_q : peer_push[PEER] ? e_push[32*PEER+:32] : h_wdata;
      wire        rx_mine = rx_push & ~rx_peer;
      wire        rx_pop  = h_ack & sel_reg & h_addr[3:0] == 4'd3;
      vn_fifo u_tx (.clk(clk), .rst_n(rstn), .clr(fclrp), .push(tx_push), .din(tx_d), .pop(tx_pop),
                    .dout(tx_q), .empty(tx_empty), .full(tx_full), .count(tx_cnt));
      vn_fifo u_rx (.clk(clk), .rst_n(rstn), .clr(fclrp), .push(rx_mine), .din(rx_d), .pop(rx_pop),
                    .dout(rx_q), .empty(rx_empty), .full(rx_full), .count(rx_cnt));
      assign e_push[32*e+:32] = rx_d;
      assign peer_push[e]     = rx_push & rx_peer;
      // no room for one more, counting a word that is on its way in
      wire        rx_nofit    = rx_cnt[2] | (rx_cnt == 3'd3 & rx_mine);
      assign tx_nofit[e]      = tx_cnt[2] | (tx_cnt == 3'd3 & peer_push[PEER]);
      assign rx_ne[e] = ~rx_empty;

      // program and data memory; the host gets any cycle the engine leaves free
      wire        c_en, c_we;
      wire [8:0]  c_addr;
      wire [3:0]  c_bm;
      wire [31:0] c_din;
      reg         hm_wr, hm_rd, hm_got;
      reg  [8:0]  hm_addr;
      reg  [31:0] hm_d;
      wire        hm_go = (hm_wr | hm_rd) & ~c_en;
      always @(posedge clk or negedge rstn)
        if (!rstn) begin hm_wr <= 1'b0; hm_rd <= 1'b0; hm_got <= 1'b0; hm_addr <= 9'd0; hm_d <= 32'd0; end
        else begin
          if (hm_go) begin hm_wr <= 1'b0; hm_rd <= 1'b0; end
          hm_got <= hm_go & hm_rd;
          if (hm_got) hm_d <= m_q;
          if (h_wr & sel_mem) begin hm_wr <= 1'b1; hm_addr <= h_addr[8:0]; hm_d <= h_wdata; end
          if (h_rd & sel_mem) begin hm_rd <= 1'b1; hm_addr <= h_addr[8:0]; end
        end
      wire        m_en   = c_en | hm_go;
      wire        m_we   = c_en ? c_we : hm_wr;
      wire [8:0]  m_addr = c_en ? c_addr : hm_addr;
      wire [3:0]  m_bm   = c_en ? c_bm : 4'hf;
      wire [31:0] m_d    = c_en ? c_din : hm_d;
      vn_mem u_mem (.clk(clk), .en(m_en), .we(m_we), .addr(m_addr), .bm(m_bm), .din(m_d), .dout(m_q));

      // logical inputs
      wire [3:0] i_now, i_prev;
      for (i = 0; i < 4; i = i + 1) begin : g_i
        assign i_now[i]  = sy2_32[im[5*i+:5]];
        assign i_prev[i] = sy3_32[im[5*i+:5]];
      end
      wire        fine_out, fbit, fzero, fev, fpol, cpol;
      wire [5:0]  ffrac, ofrac;
      wire [23:0] ft, dbg_t;
      wire [6:0]  cal_a, cal_b;
      wire [3:0]  o_lvl, o_oe;
      wire [2:0]  b_lvl;
      wire        b_oe;
      wire [31:0] status;
      vn_inline u_in (.clk(clk), .rst_n(rstn), .a(raw32[im[4:0]]), .now(now), .n_rise(ci_r),
                      .n_fall(ci_f), .sfrac(ffrac), .szero(fzero), .sbit(fbit), .ev(fev), .ev_pol(fpol),
                      .ev_t(ft), .cal_a(cal_a), .cal_b(cal_b), .cal_pol(cpol), .snap(e_snap[64*e+:64]));
      assign e_edge[e] = fev;

      vn_engine u_eng (
          .clk(clk), .rst_n(rstn), .now(now), .epoch(epoch), .run(run[e]), .entry(entry),
          .clr_sticky(fclrp), .status(status), .dbg_t(dbg_t),
          .mem_en(c_en), .mem_we(c_we), .mem_addr(c_addr), .mem_bm(c_bm), .mem_din(c_din), .mem_dout(m_q),
          .tx_data(tx_q), .tx_empty(tx_empty), .tx_pop(tx_pop),
          .tx_full(tx_full), .tx_feed(tx_feed),
          .rx_data(rx_d), .rx_push(rx_push), .rx_peer(rx_peer),
          .rx_full(rx_nofit), .px_full(tx_nofit[PEER]),
          .o_lvl(o_lvl), .o_frac(ofrac), .o_oe(o_oe), .b_lvl(b_lvl), .b_oe(b_oe), .fine_out(fine_out),
          .i_now(i_now), .i_prev(i_prev), .fine_bit(fbit), .fine_frac(ffrac), .fine_zero(fzero),
          .fine_ev(fev), .fine_pol(fpol), .fine_t(ft),
          .flags(flags), .flag_set(fset[4*e+:4]), .flag_clr(fclr[4*e+:4]));

      // o0 through the output line; the others get one matching flop
      wire y0;
      vn_outline u_out (.clk(clk), .rst_n(rstn), .lvl(o_lvl[0]), .frac(ofrac), .fine(fine_out),
                        .n_rise(co_r), .n_fall(co_f), .trim_r(tr_r), .trim_f(tr_f), .y(y0));
      reg [5:0] lq;
      reg [4:0] oq;
      always @(posedge clk or negedge rstn)
        if (!rstn) begin lq <= 6'b111111; oq <= 5'd0; end
        else begin lq <= {b_lvl, o_lvl[3:1]}; oq <= {b_oe, o_oe}; end
      assign pin_lvl[NO*e+:NO] = {lq, y0};
      assign pin_oe[NO*e+:NO]  = {{3{oq[4]}}, oq[3:0]};

      reg [31:0] rd;
      always @*
        case (h_addr[3:0])
          4'd0: rd = {8'd0, od, om};
          4'd1: rd = {12'd0, im};
          4'd2: rd = {status[31:24], 1'b0, rx_cnt, 1'b0, tx_cnt, status[15:0]};
          4'd3: rd = rx_q;
          4'd4: rd = {tr_f, 3'd0, co_f, tr_r, 3'd0, co_r};
          4'd5: rd = {15'd0, cpol, 1'b0, cal_b, 1'b0, cal_a};
          4'd6: rd = {8'd0, ft};
          4'd7: rd = {7'd0, ci_f, 7'd0, ci_r};
          4'd8: rd = {24'd0, entry};
          4'd9: rd = {8'd0, dbg_t};
          4'd10: rd = {17'd0, bm};
          default: rd = 32'd0;
        endcase
      assign e_rdata[32*e+:32] = sel_mem ? hm_d : sel_reg ? rd : 32'd0;
      wire _unused = &{1'b0, rx_full, status[23:16]};
    end
  endgenerate

  // ---- output crossbar: pad destinations 0-7 uio, 8-13 uo[5:0], 16-19 nets ---
  // Open-drain pins drive only lows.  Several drivers on one pad: lows win.
  reg [13:0] pad_lvl, pad_oe;
  reg [3:0]  netv;
  integer a, b;
  always @* begin
    pad_lvl = 14'h3fff; pad_oe = 14'd0; netv = 4'hf;
    for (a = 0; a < NO*NE; a = a + 1) begin
      for (b = 0; b < 14; b = b + 1)
        if (osel[5*a+:5] == b[4:0]) begin
          pad_lvl[b] = pad_lvl[b] & (pin_lvl[a] | (b < 8 & ~pin_oe[a]));
          pad_oe[b]  = pad_oe[b] | (pin_oe[a] & ~(pin_od[a] & pin_lvl[a]));
        end
      for (b = 0; b < 4; b = b + 1)
        if (osel[5*a+:5] == 5'd16 + b[4:0]) netv[b] = netv[b] & (pin_lvl[a] | ~pin_oe[a]);
    end
  end
  assign net     = netv;
  assign uio_out = pad_lvl[7:0];
  assign uio_oe  = pad_oe[7:0];
  // uo pads that nobody owns stay high, the idle level of most serial lines
  assign uo_out  = {miso, |rx_ne, pad_lvl[13:8]};

  // ---- global registers ------------------------------------------------------
  integer g;
  reg [3:0] fs, fc;
  always @* begin
    fs = 4'd0; fc = 4'd0;
    for (g = 0; g < NE; g = g + 1) begin fs = fs | fset[4*g+:4]; fc = fc | fclr[4*g+:4]; end
  end
  always @(posedge clk or negedge rstn)
    if (!rstn) begin run <= {NE{1'b0}}; flags <= 4'd0; snap_arm <= 1'b0; snap <= 64'd0; end
    else begin
      flags <= (flags & ~fc) | fs;
      if (h_wr & is_glob)
        case (h_addr[3:0])
          4'd1: run <= h_wdata[NE-1:0];
          4'd3: flags <= (((flags & ~fc) | fs) & ~h_wdata[7:4]) | h_wdata[3:0];
          4'd5: snap_arm <= h_wdata[4];
          default: ;
        endcase
      if (snap_arm) begin
        snap <= e_snap[63:0];
        if (e_snap[63] != e_snap[0]) snap_arm <= 1'b0;
      end
    end
  reg [31:0] grd;
  always @*
    case (h_addr[3:0])
      4'd0: grd = 32'h56524E32;     // "VRN2"
      4'd1: grd = {{(32 - NE){1'b0}}, run};
      4'd2: grd = {14'd0, now};
      4'd3: grd = {28'd0, flags};
      4'd4: grd = {12'd0, sy2};
      4'd5: grd = {27'd0, snap_arm, 4'd0};
      4'd6: grd = snap[31:0];
      4'd7: grd = snap[63:32];
      default: grd = 32'd0;
    endcase
  always @* begin
    h_rdata = (is_glob & ~is_mem) ? grd : 32'd0;
    for (g = 0; g < NE; g = g + 1) h_rdata = h_rdata | e_rdata[32*g+:32];
  end
  wire _unused = &{1'b0, ena, e_edge, h_addr[14], h_addr[12:11]};
`ifdef VN_PROPS
`include "chip_props.vh"
`endif
endmodule
