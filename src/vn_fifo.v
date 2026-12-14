// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Four-word FIFO, first word falls through.
module vn_fifo (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        clr,
    input  wire        push,
    input  wire [31:0] din,
    input  wire        pop,
    output wire [31:0] dout,
    output wire        empty,
    output wire        full,
    output reg  [2:0]  count
);
  reg [31:0] m [0:3];
  reg [1:0]  w, r;
  assign empty = (count == 3'd0);
  assign full  = (count == 3'd4);
  assign dout  = m[r];
  wire do_push = push & ~full;
  wire do_pop  = pop & ~empty;
  always @(posedge clk) if (do_push) m[w] <= din;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin w <= 2'd0; r <= 2'd0; count <= 3'd0; end
    else if (clr) begin w <= 2'd0; r <= 2'd0; count <= 3'd0; end
    else begin
      if (do_push) w <= w + 2'd1;
      if (do_pop)  r <= r + 2'd1;
      count <= count + {2'd0, do_push} - {2'd0, do_pop};
    end
`ifdef VN_PROPS
`include "fifo_props.vh"
`endif
endmodule
