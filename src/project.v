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
  localparam NE = 4;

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
  // address map: 0x2000 + 256*e + word: memory of engine e
  //              0x0000 + r: global registers; 0x0010*(e+1) + r: engine e
  wire is_mem  = h_addr[13];
  wire is_glob = ~h_addr[13] & (h_addr[7:4] == 4'd0);

  reg  [3:0]  run;
  reg  [3:0]  flags;
  reg  [1:0]  snap_sel;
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

  wire [4*NE-1:0]  pin_lvl, pin_oe, pin_od;
  wire [20*NE-1:0] osel;
  wire [4*NE-1:0]  fset, fclr;
  wire [NE-1:0]    rx_ne;
  wire [32*NE-1:0] e_rdata;
  wire [64*NE-1:0] e_snap;
  wire [NE-1:0]    e_edge;

  genvar e, i;
  generate
    for (e = 0; e < NE; e = e + 1) begin : g_e
      wire sel_reg = ~h_addr[13] & (h_addr[7:4] == e + 1);
      wire sel_mem = h_addr[13] & (h_addr[9:8] == e);
      reg [19:0] om;  reg [3:0] od;
      reg [19:0] im;
      reg [31:0] cal;               // {in fall, in rise, out fall, out rise}
      reg [7:0]  entry;
      reg        fclrp;
      always @(posedge clk or negedge rstn)
        if (!rstn) begin
          om <= {20{1'b1}}; od <= 4'd0; im <= {20{1'b1}}; entry <= 8'd0; fclrp <= 1'b0;
          cal <= {8'd156, 8'd160, 8'd156, 8'd160};
        end else begin
          fclrp <= 1'b0;
          if (h_wr & sel_reg)
            case (h_addr[3:0])
              4'd0: {od, om} <= h_wdata[23:0];
              4'd1: im <= h_wdata[19:0];
              4'd2: fclrp <= 1'b1;
              4'd4: cal <= h_wdata;
              4'd8: entry <= h_wdata[7:0];
              default: ;
            endcase
        end
      assign osel[20*e+:20] = om;
      assign pin_od[4*e+:4] = od;

      // FIFOs
      wire [31:0] m_q;
      wire [31:0] tx_q, rx_d, rx_q;
      wire        tx_empty, tx_full, tx_pop, rx_empty, rx_full, rx_push;
      wire [2:0]  tx_cnt, rx_cnt;
      wire        tx_feed;
      vn_fifo u_tx (.clk(clk), .rst_n(rstn), .clr(fclrp), .push(tx_feed | (h_wr & sel_reg & h_addr[3:0] == 4'd3)),
                    .din(tx_feed ? m_q : h_wdata), .pop(tx_pop), .dout(tx_q), .empty(tx_empty), .full(tx_full), .count(tx_cnt));
      vn_fifo u_rx (.clk(clk), .rst_n(rstn), .clr(fclrp), .push(rx_push), .din(rx_d),
                    .pop(h_ack & sel_reg & h_addr[3:0] == 4'd3), .dout(rx_q), .empty(rx_empty),
                    .full(rx_full), .count(rx_cnt));
      assign rx_ne[e] = ~rx_empty;

      // program and data memory; the host gets any cycle the engine leaves free
      wire        c_en, c_we;
      wire [7:0]  c_addr;
      wire [3:0]  c_bm;
      wire [31:0] c_din;
      reg         hm_wr, hm_rd, hm_got;
      reg  [7:0]  hm_addr;
      reg  [31:0] hm_d;
      wire        hm_go = (hm_wr | hm_rd) & ~c_en;
      always @(posedge clk or negedge rstn)
        if (!rstn) begin hm_wr <= 1'b0; hm_rd <= 1'b0; hm_got <= 1'b0; hm_addr <= 8'd0; hm_d <= 32'd0; end
        else begin
          if (hm_go) begin hm_wr <= 1'b0; hm_rd <= 1'b0; end
          hm_got <= hm_go & hm_rd;
          if (hm_got) hm_d <= m_q;
          if (h_wr & sel_mem) begin hm_wr <= 1'b1; hm_addr <= h_addr[7:0]; hm_d <= h_wdata; end
          if (h_rd & sel_mem) begin hm_rd <= 1'b1; hm_addr <= h_addr[7:0]; end
        end
      vn_mem u_mem (.clk(clk), .en(c_en | hm_go), .we(c_en ? c_we : hm_wr),
                    .addr(c_en ? c_addr : hm_addr), .bm(c_en ? c_bm : 4'hf),
                    .din(c_en ? c_din : hm_d), .dout(m_q));

      // logical inputs
      wire [3:0] i_now, i_prev;
      for (i = 0; i < 4; i = i + 1) begin : g_i
        assign i_now[i]  = sy2_32[im[5*i+:5]];
        assign i_prev[i] = sy3_32[im[5*i+:5]];
      end
      wire        fine_out, fbit, fev, fpol, cpol;
      wire [5:0]  ffrac, ofrac;
      wire [23:0] ft, dbg_t;
      wire [6:0]  cal_a, cal_b;
      wire [3:0]  o_lvl, o_oe;
      wire [31:0] status;
      vn_inline u_in (.clk(clk), .rst_n(rstn), .a(raw32[im[4:0]]), .now(now), .n_rise(cal[23:16]),
                      .n_fall(cal[31:24]), .sfrac(ffrac), .sbit(fbit), .ev(fev), .ev_pol(fpol),
                      .ev_t(ft), .cal_a(cal_a), .cal_b(cal_b), .cal_pol(cpol), .snap(e_snap[64*e+:64]));
      assign e_edge[e] = fev;

      vn_engine u_eng (
          .clk(clk), .rst_n(rstn), .now(now), .epoch(epoch), .run(run[e]), .entry(entry),
          .clr_sticky(fclrp), .status(status), .dbg_t(dbg_t),
          .mem_en(c_en), .mem_we(c_we), .mem_addr(c_addr), .mem_bm(c_bm), .mem_din(c_din), .mem_dout(m_q),
          .tx_data(tx_q), .tx_empty(tx_empty), .tx_pop(tx_pop),
          .tx_full(tx_full), .tx_feed(tx_feed),
          .rx_data(rx_d), .rx_push(rx_push), .rx_full(rx_cnt[2] | (rx_cnt == 3'd3 & rx_push)),
          .o_lvl(o_lvl), .o_frac(ofrac), .o_oe(o_oe), .fine_out(fine_out),
          .i_now(i_now), .i_prev(i_prev), .fine_bit(fbit), .fine_frac(ffrac),
          .fine_ev(fev), .fine_pol(fpol), .fine_t(ft),
          .flags(flags), .flag_set(fset[4*e+:4]), .flag_clr(fclr[4*e+:4]));

      // o0 through the output line; the others get one matching flop
      wire y0;
      vn_outline u_out (.clk(clk), .rst_n(rstn), .lvl(o_lvl[0]), .frac(ofrac), .fine(fine_out),
                        .n_rise(cal[7:0]), .n_fall(cal[15:8]), .y(y0));
      reg [2:0] lq;
      reg [3:0] oq;
      always @(posedge clk or negedge rstn)
        if (!rstn) begin lq <= 3'b111; oq <= 4'd0; end
        else begin lq <= o_lvl[3:1]; oq <= o_oe; end
      assign pin_lvl[4*e+:4] = {lq, y0};
      assign pin_oe[4*e+:4]  = oq;

      reg [31:0] rd;
      always @*
        case (h_addr[3:0])
          4'd0: rd = {8'd0, od, om};
          4'd1: rd = {12'd0, im};
          4'd2: rd = {status[31:24], 1'b0, rx_cnt, 1'b0, tx_cnt, status[15:0]};
          4'd3: rd = rx_q;
          4'd4: rd = cal;
          4'd5: rd = {15'd0, cpol, 1'b0, cal_b, 1'b0, cal_a};
          4'd6: rd = {8'd0, ft};
          4'd8: rd = {24'd0, entry};
          4'd9: rd = {8'd0, dbg_t};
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
    for (a = 0; a < 4*NE; a = a + 1) begin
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
    if (!rstn) begin run <= 4'd0; flags <= 4'd0; snap_sel <= 2'd0; snap_arm <= 1'b0; snap <= 64'd0; end
    else begin
      flags <= (flags & ~fc) | fs;
      if (h_wr & is_glob)
        case (h_addr[3:0])
          4'd1: run <= h_wdata[3:0];
          4'd3: flags <= (((flags & ~fc) | fs) & ~h_wdata[7:4]) | h_wdata[3:0];
          4'd5: begin snap_sel <= h_wdata[1:0]; snap_arm <= h_wdata[4]; end
          default: ;
        endcase
      if (snap_arm) begin
        snap <= e_snap[64*snap_sel+:64];
        if (e_snap[64*snap_sel+63] != e_snap[64*snap_sel]) snap_arm <= 1'b0;
      end
    end
  reg [31:0] grd;
  always @*
    case (h_addr[3:0])
      4'd0: grd = 32'h56524E31;     // "VRN1"
      4'd1: grd = {28'd0, run};
      4'd2: grd = {14'd0, now};
      4'd3: grd = {28'd0, flags};
      4'd4: grd = {12'd0, sy2};
      4'd5: grd = {27'd0, snap_arm, 2'd0, snap_sel};
      4'd6: grd = snap[31:0];
      4'd7: grd = snap[63:32];
      default: grd = 32'd0;
    endcase
  always @* begin
    h_rdata = (is_glob & ~is_mem) ? grd : 32'd0;
    for (g = 0; g < NE; g = g + 1) h_rdata = h_rdata | e_rdata[32*g+:32];
  end
  wire _unused = &{1'b0, ena, e_edge, h_addr[14], h_addr[12:8]};
endmodule
