// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Vernier on a Zynq-7000 board, with no external wiring: the host talks through
// the JTAG cable and the pads are a wired-AND bus inside the FPGA, so the two
// engines can speak to each other.  On request, uio4-7 also go to a part on the
// board that is neither the chip nor ours: an LSM9DS1 motion sensor.  A logic
// analyser records the pads, and a lone flip-flop is there to be measured.
module top (
    input wire clk_board,
    inout wire imu_scl, inout wire imu_sda, inout wire imu_cs_ag, inout wire imu_cs_m,
    input wire imu_sdo_ag, input wire imu_sdo_m
);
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
  wire        sck, cs_n, mosi, snap, la_miso;
  wire [14:0] ctl;                  // [0] run (0 holds the chip in reset), [1] connect the sensor,
  wire        imu_on = ctl[1];      // [2] SPI transactions go to the logic analyser
  wire        to_la  = ctl[2];
  wire        loop   = ctl[3];      // [3] uo0-4 come back in on ui0-4: wires beyond the eight bidirectional ones
  wire [7:0]  down   = ctl[11:4];   // [11:4] pads that are pulled down, not up, when nobody drives
  reg  [63:0] stat;
  wire [7:0]  uo;
  jtag_spi u_js (.tck(tck), .tdi(tdi), .sel(sel), .capture(cap), .shift(sh), .tdo(tdo),
                 .sck(sck), .cs_n(cs_n), .mosi(mosi), .miso(to_la ? la_miso : uo[7]), .ctl(ctl), .snap(snap),
                 .stat(stat));

  // ---- status: a free-running count of chip clocks, to measure the clock ------
  reg [39:0] cyc = 40'd0;
  reg [2:0]  sn = 3'd0;
  reg [2:0]  rs = 3'd0, up = 3'd0;
  always @(posedge clk) begin
    cyc <= cyc + 40'd1;
    sn  <= {sn[1:0], snap};
    if (sn[2] != sn[1]) stat <= {8'hA5, 7'd0, locked, 8'd0, cyc};
    rs  <= {rs[1:0], locked & ctl[0]};
    up  <= {up[1:0], locked};
  end

  // ---- the chip and its pads --------------------------------------------------
  wire [7:0] uio_out, uio_oe, outside;
  wire [7:0] pad = (uio_oe & uio_out | ~uio_oe & ~down) & outside;
  wire       ff_q;
  wire [4:0] ui  = loop ? uo[4:0] : {1'b1, ff_q, 1'b1, imu_sdo_m | ~imu_on, imu_sdo_ag | ~imu_on};
  tt_um_conboy_vernier u_chip (
      .ui_in({mosi, cs_n | to_la, sck, ui}), .uo_out(uo), .uio_in(pad), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(clk), .rst_n(rs[2]));

  wire [3:0] pin;
  assign outside = {pin | {4{~imu_on}}, 4'hf};
  IOBUF u_scl (.I(uio_out[4]), .T(~(uio_oe[4] & imu_on)), .O(pin[0]), .IO(imu_scl));
  IOBUF u_sda (.I(uio_out[5]), .T(~(uio_oe[5] & imu_on)), .O(pin[1]), .IO(imu_sda));
  IOBUF u_cag (.I(uio_out[6]), .T(~(uio_oe[6] & imu_on)), .O(pin[2]), .IO(imu_cs_ag));
  IOBUF u_cm  (.I(uio_out[7]), .T(~(uio_oe[7] & imu_on)), .O(pin[3]), .IO(imu_cs_m));

  // ---- a flip-flop to be measured: D on uio0, clock on uio1, Q on ui3 ----------
  (* keep, DONT_TOUCH = "yes" *) FDRE #(.INIT(1'b0)) u_part (.C(pad[1]), .CE(1'b1), .R(1'b0), .D(pad[0]), .Q(ff_q));

  logic_an u_la (.clk(clk), .rst_n(up[2]), .in({ui[1:0], uo[5:0], pad}), .sck(sck), .cs_n(cs_n | ~to_la),
                 .mosi(mosi), .miso(la_miso));
endmodule
