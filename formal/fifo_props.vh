// SPDX-License-Identifier: Apache-2.0
// Queue order and count: follow one word the solver picks, at any position.
  reg f_init = 1'b1;
  always @(posedge clk) f_init <= 1'b0;
  always @* assume (rst_n == !f_init);
  (* anyconst *) wire [31:0] tag;
  reg [2:0] ahead = 3'd0;  reg armed = 1'b0;     // `tag` is in the queue with `ahead` words before it
  (* anyseq *) wire pick;
  wire [1:0] f_diff = w - r;
  wire [1:0] f_at = r + ahead[1:0];
  wire in = push & !full, out = pop & !empty;
  always @(posedge clk)
    if (!rst_n || clr) armed <= 1'b0;
    else if (!armed) begin
      if (in && pick && din == tag) begin armed <= 1'b1; ahead <= count - {2'd0, out}; end
    end else if (out) begin
      if (ahead == 3'd0) armed <= 1'b0; else ahead <= ahead - 3'd1;
    end
  always @(posedge clk) if (rst_n) begin
    a_count: assert (count <= 3'd4 && f_diff == count[1:0]);
    if (armed) a_window: assert (ahead < count && m[f_at] == tag);
    if (armed && ahead == 3'd0) a_order: assert (dout == tag);
  end
