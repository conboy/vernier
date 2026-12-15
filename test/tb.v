`default_nettype none
`timescale 1ns / 1ps
// Pads are modelled as wires with pull-ups and a fixed delay each way.
`ifndef PAD_OUT
  `define PAD_OUT 4.0
  `define PAD_IN  3.0
`endif
module tb ();
`ifdef DUMP
  initial begin $dumpfile("tb.fst"); $dumpvars(0, tb); #1; end
`endif
  reg clk, rst_n, ena;
  reg [7:0] ui_in;
  wire [7:0] uo_out, uio_out, uio_oe;
  wire [7:0] uio_in;

  // the outside world's drivers on the bidirectional pads
  reg [7:0] ext_lvl, ext_oe, pull_low;
  initial pull_low = 8'h00;
  wire [7:0] pad;
  wire [7:0] uo;
  assign #(`PAD_OUT) uo = uo_out;
  genvar i;
  generate for (i = 0; i < 8; i = i + 1) begin : g_pad
    assign (weak0, weak1) pad[i] = ~pull_low[i];
    reg o, oe;
    initial begin o = 1'b1; oe = 1'b0; end
    always @(uio_out[i]) o  <= #(`PAD_OUT) uio_out[i];
    always @(uio_oe[i])  oe <= #(`PAD_OUT) uio_oe[i];
    assign pad[i] = oe ? o : 1'bz;
    assign pad[i] = ext_oe[i] ? ext_lvl[i] : 1'bz;
    reg in;
    always @(pad[i]) in <= #(`PAD_IN) (pad[i] === 1'b0) ? 1'b0 : (pad[i] === 1'bx) ? 1'bx : 1'b1;
    assign uio_in[i] = in;
  end endgenerate

`ifdef GL_TEST
  wire VPWR = 1'b1, VGND = 1'b0;
`ifdef SDF_FILE
  // real cell and wire delays from the layout, so the delay lines are the real ones
  initial $sdf_annotate(`SDF_FILE, user_project);
`endif
`endif
  tt_um_conboy_vernier user_project (
`ifdef GL_TEST
      .VPWR(VPWR), .VGND(VGND),
`endif
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out),
      .uio_oe(uio_oe), .ena(ena), .clk(clk), .rst_n(rst_n));
endmodule
