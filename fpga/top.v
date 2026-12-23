// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Vernier on a Zynq-7000 board, with no external wiring: the host talks through
// the JTAG cable and the pads are a wired-AND bus inside the FPGA, so the two
// engines can speak to each other.  No package pin is driven; the only one used
// is the board clock.
module top (input wire clk_board);
  // ---- 60 MHz from 100 MHz ----------------------------------------------------
  wire ck_in, fb, pll60, clk, locked;
  IBUF u_ib (.I(clk_board), .O(ck_in));
  PLLE2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(9), .DIVCLK_DIVIDE(1), .CLKOUT0_DIVIDE(15)) u_pll (
      .CLKIN1(ck_in), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(fb), .CLKFBOUT(fb), .CLKOUT0(pll60),
      .LOCKED(locked), .RST(1'b0), .PWRDWN(1'b0),
      .DADDR(7'd0), .DI(16'd0), .DEN(1'b0), .DWE(1'b0), .DCLK(1'b0));
  BUFG u_bg (.I(pll60), .O(clk));

  // ---- JTAG -------------------------------------------------------------------
  wire jt, tck, tdi, tdo, sel, cap, sh;
  BSCANE2 #(.JTAG_CHAIN(1)) u_bs (.TCK(jt), .TDI(tdi), .TDO(tdo), .SEL(sel), .CAPTURE(cap), .SHIFT(sh),
                                  .UPDATE(), .DRCK(), .RESET(), .RUNTEST(), .TMS());
  BUFG u_bt (.I(jt), .O(tck));
  wire        sck, cs_n, mosi, snap;
  wire [14:0] ctl;                  // [0] run (0 holds the chip in reset)
  reg  [63:0] stat;
  wire [7:0]  uo;
  jtag_spi u_js (.tck(tck), .tdi(tdi), .sel(sel), .capture(cap), .shift(sh), .tdo(tdo),
                 .sck(sck), .cs_n(cs_n), .mosi(mosi), .miso(uo[7]), .ctl(ctl), .snap(snap), .stat(stat));

  // ---- status: a free-running count of chip clocks, to measure the clock ------
  reg [39:0] cyc = 40'd0;
  reg [2:0]  sn = 3'd0;
  reg [2:0]  rs = 3'd0;
  always @(posedge clk) begin
    cyc <= cyc + 40'd1;
    sn  <= {sn[1:0], snap};
    if (sn[2] != sn[1]) stat <= {8'hA5, 7'd0, locked, 8'd0, cyc};
    rs  <= {rs[1:0], locked & ctl[0]};
  end

  // ---- the chip and its pads --------------------------------------------------
  wire [7:0] uio_out, uio_oe;
  wire [7:0] pad = uio_out | ~uio_oe;     // pulled up when nobody drives
  tt_um_conboy_vernier u_chip (
      .ui_in({mosi, cs_n, sck, 5'h1f}), .uo_out(uo), .uio_in(pad), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(clk), .rst_n(rs[2]));
endmodule
