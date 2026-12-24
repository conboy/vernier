// SPDX-License-Identifier: Apache-2.0
// The chip in Verilator, driven line by line from standard input (simlink.py is the other end):
//   x HEX      one SPI transaction on the host port; prints what came back
//   w NS       let time pass
//   r          reset
//   d OE LVL UI DOWN LOOP   the outside world: drives uio pads (hex: which, levels) and ui0-4;
//                 DOWN: uio pads with a pull-down; LOOP = 1: ui0-4 are wired to uo0-4
//   l          flush the log of pad levels, print the time
// Pads are a wired AND, 4 ns out and 3 ns in, the same as in test/tb.v.
`timescale 1ns / 1ps
module simtop;
  reg        clk = 1'b1, rst_n = 1'b0;
  reg        sck = 1'b0, cs_n = 1'b1, mosi = 1'b0;
  reg  [4:0] ui = 5'h1f;
  reg  [7:0] ext_oe = 8'h00, ext_lvl = 8'hff, down = 8'h00;
  reg        loop = 1'b0;
  wire [7:0] uo, o, oe;
  reg  [7:0] o_d = 8'hff, uo_d = 8'h00, pad_d = 8'hff;
  wire [7:0] pad = o_d & (ext_lvl | ~ext_oe);
  reg        begun = 1'b0;                        // simulators disagree on whether a level that is there from
  initial #1 begun = 1'b1;                        // time 0 on counts as a change; this one does everywhere
  always #8.333 clk = ~clk;
  genvar i;
  generate for (i = 0; i < 8; i = i + 1) begin : g_pad           // one by one: edges of their own
    wire level = oe[i] ? o[i] : ~down[i];
    always @(level or begun)  o_d[i]   <= #4.0 level;
    always @(uo[i] or begun)  uo_d[i]  <= #4.0 uo[i];
    always @(pad[i] or begun) pad_d[i] <= #3.0 pad[i];
  end endgenerate
  wire [4:0] ui_p = loop ? uo_d[4:0] : ui;
  reg  [4:0] ui_d = 5'h1f;
  always @(ui_p or begun) ui_d <= #3.0 ui_p;
  tt_um_conboy_vernier u_chip (.ui_in({mosi, cs_n, sck, ui_d}), .uo_out(uo), .uio_in(pad_d), .uio_out(o), .uio_oe(oe),
                               .ena(1'b1), .clk(clk), .rst_n(rst_n));

  integer log, len, k, b;
  wire [15:0] seen = {ui_p[1:0], uo_d[5:0], pad};
  always @(seen) $fwrite(log, "%0d %h\n", longint'($realtime * 1000.0), seen);

  string line, name;
  reg [7:0] tx, rx;
  real ns;
  initial begin
    if (!$value$plusargs("log=%s", name)) name = "pads.log";
    log = $fopen(name, "w");
    #100 rst_n = 1'b1;
    #200;
    while ($fgets(line, 32'h8000_0000) != 0) begin
      case (line.getc(0))
        "x": begin
          len = 0;
          for (k = 2; k < line.len() && line.getc(k) > 32; k = k + 1) len = k + 1;
          cs_n = 1'b0; #60;
          for (k = 2; k < len; k = k + 2) begin
            tx = line.substr(k, k + 1).atohex();
            for (b = 7; b >= 0; b = b - 1) begin
              mosi = tx[b]; #60; rx[b] = uo_d[7]; sck = 1'b1; #60; sck = 1'b0;
            end
            $write("%h", rx);
          end
          #60 cs_n = 1'b1; #200;
          $write("\n");
        end
        "w": begin void'($sscanf(line.substr(2, line.len() - 1), "%f", ns)); #(ns); $write("ok\n"); end
        "r": begin rst_n = 1'b0; #100 rst_n = 1'b1; #200; $write("ok\n"); end
        "d": begin void'($sscanf(line.substr(2, line.len() - 1), "%h %h %h %h %h", ext_oe, ext_lvl, ui, down, loop)); #1; $write("ok\n"); end
        "l": begin $fflush(log); $write("%0d\n", longint'($realtime * 1000.0)); end
        default: $write("? %s\n", line);
      endcase
      $fflush(32'h8000_0001);
    end
    $finish;
  end
endmodule
